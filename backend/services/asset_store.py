"""
Asset Store - Persists binary assets in MongoDB for production environments
where the filesystem is ephemeral (Kubernetes pods).

Assets are stored in a 'project_assets' collection with:
- project_id: str
- filename: str
- data: base64-encoded string
- content_type: str
"""
import asyncio
import base64
import logging
import hashlib
import os
import re
from tempfile import NamedTemporaryFile
from pathlib import Path
from pymongo import MongoClient
from gridfs import GridFSBucket
from motor.motor_asyncio import AsyncIOMotorGridFSBucket

logger = logging.getLogger(__name__)

# Limit concurrent MongoDB asset queries to avoid Atlas M0 timeouts
_asset_semaphore = asyncio.Semaphore(5)
_LARGE_SLIDEKILN = 8 * 1024 * 1024


def archived_avatar_filename(filename):
    return bool(re.fullmatch(r'heygen-saved-[0-9a-f]{32}\.(?:mp4|webm)', filename))


def _chunked_slidekiln(filename, size):
    return filename.endswith('.sk.html') and size > _LARGE_SLIDEKILN


def _chunked_asset(filename, size):
    return _chunked_slidekiln(filename, size) or size > _LARGE_SLIDEKILN and archived_avatar_filename(filename)


def _get_content_type(filename: str) -> str:
    """Determine content type from filename extension."""
    ext = Path(filename).suffix.lower()
    ct_map = {
        '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
        '.webp': 'image/webp', '.gif': 'image/gif', '.svg': 'image/svg+xml',
        '.mp3': 'audio/mpeg', '.wav': 'audio/wav', '.ogg': 'audio/ogg',
        '.mp4': 'video/mp4', '.webm': 'video/webm',
    }
    return ct_map.get(ext, 'application/octet-stream')


async def store_asset_async(db, project_id: str, filename: str, file_path: str):
    """Store a file in MongoDB using an existing async motor db connection.
    This is the PREFERRED method for all async contexts (routes, services)."""
    try:
        size = Path(file_path).stat().st_size
        if _chunked_asset(filename, size):
            digest_state = hashlib.sha256()
            with open(file_path, 'rb') as source:
                while block := source.read(256 * 1024):
                    digest_state.update(block)
            digest = digest_state.hexdigest()
            previous = await db.project_assets.find_one({'project_id':project_id,'filename':filename},
                {'gridfs_id':1,'sha256':1})
            if previous and previous.get('gridfs_id') and previous.get('sha256') == digest:
                return True
            bucket = AsyncIOMotorGridFSBucket(db, bucket_name='slidekiln_assets')
            with open(file_path, 'rb') as source:
                ident = await bucket.upload_from_stream(filename, source,
                    metadata={'project_id': project_id, 'filename': filename})
            try:
                await db.project_assets.update_one({'project_id':project_id,'filename':filename},
                    {'$set':{'project_id':project_id,'filename':filename,'gridfs_id':ident,
                             'content_type':_get_content_type(filename) if archived_avatar_filename(filename) else 'text/html',
                             'size':size,'sha256':digest},'$unset':{'data':''}},upsert=True)
            except Exception:
                await bucket.delete(ident)
                raise
            return True
        with open(file_path, 'rb') as source:
            raw_data = source.read()
        data_b64 = base64.b64encode(raw_data).decode('ascii')
        content_type = _get_content_type(filename)
        
        result = await db.project_assets.update_one(
            {"project_id": project_id, "filename": filename},
            {"$set": {
                "project_id": project_id,
                "filename": filename,
                "data": data_b64,
                "content_type": content_type,
            }},
            upsert=True
        )
        
        action = "inserted" if result.upserted_id else "updated"
        logger.info(f"Asset {action} in MongoDB: {project_id}/{filename} ({len(raw_data)} bytes)")
        return True
    except Exception as e:
        logger.error(f"Failed to store asset in MongoDB: {project_id}/{filename} - {e}")
        return False


def store_asset_sync(mongo_url: str, db_name: str, project_id: str, filename: str, file_path: str):
    """Store a file in MongoDB (synchronous, for startup/background tasks only).
    NOTE: This creates a new MongoClient per call. For batch operations, use
    the unified startup_asset_sync in server.py which reuses a single client."""
    try:
        size = Path(file_path).stat().st_size
        with open(file_path, 'rb') as f:
            if _chunked_asset(filename, size):
                state = hashlib.sha256()
                while block := f.read(256 * 1024):state.update(block)
                digest = state.hexdigest()
                data = None
            else:
                data = base64.b64encode(f.read()).decode('ascii')

        content_type = _get_content_type(filename)

        is_atlas = "mongodb.net" in mongo_url or "mongodb+srv" in mongo_url
        sel_timeout = 60000 if is_atlas else 10000
        conn_timeout = 60000 if is_atlas else 10000
        sock_timeout = 120000 if is_atlas else 30000
        client = MongoClient(
            mongo_url,
            serverSelectionTimeoutMS=sel_timeout,
            connectTimeoutMS=conn_timeout,
            socketTimeoutMS=sock_timeout,
            retryWrites=True,
        )
        db = client[db_name]
        if data is None:
            previous = db.project_assets.find_one({'project_id':project_id,'filename':filename},
                {'gridfs_id':1,'sha256':1})
            if previous and previous.get('gridfs_id') and previous.get('sha256') == digest:
                client.close()
                return
            bucket = GridFSBucket(db, bucket_name='slidekiln_assets')
            with open(file_path, 'rb') as source:
                ident = bucket.upload_from_stream(filename, source,
                    metadata={'project_id':project_id,'filename':filename})
            try:
                db.project_assets.update_one({'project_id':project_id,'filename':filename},
                    {'$set':{'project_id':project_id,'filename':filename,'gridfs_id':ident,
                             'content_type':content_type if archived_avatar_filename(filename) else 'text/html',
                             'size':size,'sha256':digest},'$unset':{'data':''}},upsert=True)
            except Exception:
                bucket.delete(ident)
                raise
            finally:
                client.close()
            return
        db.project_assets.update_one(
            {"project_id": project_id, "filename": filename},
            {"$set": {
                "project_id": project_id,
                "filename": filename,
                "data": data,
                "content_type": content_type,
            }},
            upsert=True
        )
        client.close()
        logger.info(f"Stored asset in MongoDB (sync): {project_id}/{filename}")
    except Exception as e:
        logger.warning(f"Failed to store asset in MongoDB (sync): {e}")


def retrieve_asset_sync(mongo_url: str, db_name: str, project_id: str, filename: str, dest_path: str) -> bool:
    """Retrieve a file from MongoDB to local filesystem (synchronous).
    Returns True if the file was restored."""
    try:
        is_atlas = "mongodb.net" in mongo_url or "mongodb+srv" in mongo_url
        sel_timeout = 60000 if is_atlas else 10000
        conn_timeout = 60000 if is_atlas else 10000
        sock_timeout = 120000 if is_atlas else 30000
        client = MongoClient(
            mongo_url,
            serverSelectionTimeoutMS=sel_timeout,
            connectTimeoutMS=conn_timeout,
            socketTimeoutMS=sock_timeout,
            retryReads=True,
        )
        db = client[db_name]
        doc = db.project_assets.find_one(
            {"project_id": project_id, "filename": filename},
            {"_id": 0}
        )
        if not doc or not (doc.get('data') or doc.get('gridfs_id')):
            client.close()
            return False

        Path(dest_path).parent.mkdir(parents=True, exist_ok=True)
        with open(dest_path, 'wb') as f:
            if doc.get('gridfs_id'):
                GridFSBucket(db, bucket_name='slidekiln_assets').download_to_stream(doc['gridfs_id'], f)
            else:
                f.write(base64.b64decode(doc['data']))
        client.close()

        logger.info(f"Restored asset from MongoDB: {project_id}/{filename}")
        return True
    except Exception as e:
        logger.warning(f"Failed to retrieve asset from MongoDB: {e}")
        return False


async def restore_asset_to_path(db, project_id, filename, destination):
    """Restore large executable modules atomically with bounded memory."""
    import uuid
    target = Path(destination)
    partial = target.with_name(target.name + '.' + uuid.uuid4().hex + '.partial')
    try:
        doc = await db.project_assets.find_one({'project_id':project_id,'filename':filename}, {'_id':0})
        if not doc or not (doc.get('gridfs_id') or doc.get('data')):
            return False
        target.parent.mkdir(parents=True, exist_ok=True)
        with partial.open('wb') as output:
            if doc.get('gridfs_id'):
                source = await AsyncIOMotorGridFSBucket(db,bucket_name='slidekiln_assets').open_download_stream(doc['gridfs_id'])
                try:
                    total = 0
                    while block := await source.read(256 * 1024):
                        total += len(block)
                        if total > 384 * 1024 * 1024:
                            raise ValueError('Pacote salvo excede o limite seguro.')
                        output.write(block)
                finally:
                    # Motor GridOut.close is a synchronous delegated method.
                    source.close()
            else:
                output.write(base64.b64decode(doc['data']))
        partial.replace(target)
        return True
    finally:
        partial.unlink(missing_ok=True)


async def retrieve_asset_async(db, project_id: str, filename: str) -> tuple:
    """Retrieve asset data and content_type from MongoDB (async).
    Returns (bytes, content_type) or (None, None).
    Uses semaphore to limit concurrent queries and prevent Atlas M0 timeouts."""
    if db is None:
        logger.warning("retrieve_asset_async called with db=None")
        return None, None
    
    async with _asset_semaphore:
        for attempt in range(2):
            try:
                doc = await db.project_assets.find_one(
                    {"project_id": project_id, "filename": filename},
                    {"_id": 0, "data": 1, "gridfs_id": 1, "content_type": 1}
                )
                if not doc or not (doc.get('data') or doc.get('gridfs_id')):
                    if attempt == 0:
                        logger.info(f"Asset not in MongoDB: {project_id}/{filename}")
                    return None, None
                if doc.get('gridfs_id'):
                    stream = await AsyncIOMotorGridFSBucket(db, bucket_name='slidekiln_assets').open_download_stream(doc['gridfs_id'])
                    data = await stream.read()
                else:
                    data = base64.b64decode(doc['data'])
                logger.info(f"Retrieved asset from MongoDB: {project_id}/{filename} ({len(data)} bytes)")
                return data, doc.get('content_type', 'application/octet-stream')
            except Exception as e:
                logger.warning(f"Failed async retrieve of asset (attempt {attempt+1}): {project_id}/{filename}: {e}")
                if attempt == 0:
                    await asyncio.sleep(2)
        return None, None


def restore_project_assets_sync(mongo_url: str, db_name: str, project_id: str, assets_dir: str) -> int:
    """Restore missing assets only, without loading the project library into memory."""
    client = None
    restored = 0
    try:
        is_atlas = "mongodb.net" in mongo_url or "mongodb+srv" in mongo_url
        sel_timeout = 60000 if is_atlas else 10000
        conn_timeout = 60000 if is_atlas else 10000
        sock_timeout = 120000 if is_atlas else 30000
        client = MongoClient(
            mongo_url,
            serverSelectionTimeoutMS=sel_timeout,
            connectTimeoutMS=conn_timeout,
            socketTimeoutMS=sock_timeout,
            retryReads=True,
        )
        db = client[db_name]
        dest = Path(assets_dir)
        dest.mkdir(parents=True, exist_ok=True)
        present = sorted(path.name for path in dest.iterdir() if path.is_file())
        query = {"project_id": project_id}
        # Bound the query for projects with very large libraries. The fallback
        # still iterates a bounded cursor and never writes an existing file.
        if present and len(present) <= 4096:
            query["filename"] = {"$nin": present}
        with db.project_assets.find(
            query, {"_id": 0, "filename": 1, "data": 1, "gridfs_id": 1}
        ).batch_size(8) as docs:
            for doc in docs:
                filename = doc.get('filename')
                if (not isinstance(filename, str) or not filename or filename in ('.', '..')
                        or any(c in filename for c in '/\\:\0')):
                    continue
                target = dest / filename
                if target.exists() or not (doc.get('data') or doc.get('gridfs_id')):
                    continue
                partial = None
                try:
                    with NamedTemporaryFile(dir=dest, prefix='.scorm-restore-', suffix='.partial', delete=False) as stream:
                        partial = Path(stream.name)
                        if doc.get('gridfs_id'):
                            GridFSBucket(db, bucket_name='slidekiln_assets').download_to_stream(doc['gridfs_id'], stream)
                        else:
                            stream.write(base64.b64decode(doc['data']))
                    # Publish a complete file only, and never overwrite an upload
                    # or another export which restored the same missing original.
                    os.link(partial, target)
                    restored += 1
                except FileExistsError:
                    pass
                except Exception as exc:
                    logger.warning("Could not restore an export asset: %s", exc)
                finally:
                    if partial is not None:
                        partial.unlink(missing_ok=True)
    except Exception as e:
        logger.warning(f"Failed to restore project assets: {e}")
    finally:
        if client is not None:
            client.close()
    return restored



# ---------------------------------------------------------------------------
# Company assets (Brand Library) — stored in a separate `company_assets`
# collection so per-project queries don't scan brand imagery and vice-versa.
# Same base64 storage pattern as project_assets: survives K8s pod restarts.
# ---------------------------------------------------------------------------

async def store_company_asset_async(db, company_id: str, asset_id: str, filename: str, file_path: str) -> bool:
    """Persist a Brand Library asset in MongoDB. Keyed by (company_id, asset_id)
    so two assets with the same filename within the same company are still
    distinguishable."""
    try:
        with open(file_path, "rb") as f:
            raw = f.read()
        data_b64 = base64.b64encode(raw).decode("ascii")
        ct = _get_content_type(filename)
        await db.company_assets.update_one(
            {"company_id": company_id, "asset_id": asset_id},
            {"$set": {
                "company_id": company_id,
                "asset_id": asset_id,
                "filename": filename,
                "data": data_b64,
                "content_type": ct,
            }},
            upsert=True,
        )
        logger.info(f"Brand asset stored in MongoDB: {company_id}/{asset_id} ({len(raw)} bytes)")
        return True
    except Exception as e:
        logger.error(f"Failed to store brand asset {company_id}/{asset_id}: {e}")
        return False


async def retrieve_company_asset_async(db, company_id: str, asset_id: str) -> tuple:
    """Fetch a Brand Library asset by (company_id, asset_id). Returns
    (bytes, content_type) or (None, None) when not found."""
    if db is None:
        return None, None
    async with _asset_semaphore:
        try:
            doc = await db.company_assets.find_one(
                {"company_id": company_id, "asset_id": asset_id},
                {"_id": 0, "data": 1, "content_type": 1},
            )
            if not doc or not doc.get("data"):
                return None, None
            return base64.b64decode(doc["data"]), doc.get("content_type", "application/octet-stream")
        except Exception as e:
            logger.warning(f"retrieve_company_asset_async failed for {company_id}/{asset_id}: {e}")
            return None, None


async def delete_company_asset_async(db, company_id: str, asset_id: str) -> bool:
    """Hard-delete a Brand Library asset blob. Caller is responsible for
    removing the metadata document in the `company_assets_meta` collection."""
    if db is None:
        return False
    try:
        await db.company_assets.delete_one({"company_id": company_id, "asset_id": asset_id})
        return True
    except Exception as e:
        logger.warning(f"delete_company_asset_async failed for {company_id}/{asset_id}: {e}")
        return False
