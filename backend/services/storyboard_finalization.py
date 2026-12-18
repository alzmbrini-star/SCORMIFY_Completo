"""Persist a worker terminal state before asyncio.run waits for loop cleanup."""


async def finalize_before_cleanup(work, succeeded, failed, stop_heartbeat):
    try:
        result = await work()
        succeeded(result)
    except BaseException as exc:
        failed(exc)
    finally:
        # Also stops renewal if persistence itself fails. No retry or new run.
        stop_heartbeat()
