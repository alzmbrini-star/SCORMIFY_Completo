// Unicode only: no remote images, provider calls or customer data.
export const EDITOR_EMOJIS=[
 ['😀','Sorriso'],['😊','Alegria'],['🤝','Trabalho em equipe'],['👏','Parabéns'],['👍','Aprovação'],['❤️','Cuidado e empatia'],
 ['💡','Ideia'],['🎯','Objetivo'],['✅','Concluído'],['❌','Incorreto'],['⚠️','Atenção'],['❓','Pergunta'],
 ['📚','Aprendizagem'],['📖','Leitura'],['📝','Anotação'],['🎓','Educação'],['🧠','Conhecimento'],['🔍','Investigar'],
 ['🚀','Avançar'],['⭐','Destaque'],['🏆','Conquista'],['🎉','Comemorar'],['📌','Importante'],['🧩','Desafio'],
 ['👥','Equipe'],['💬','Diálogo'],['👂','Escuta'],['🌱','Desenvolvimento'],['🛡️','Segurança'],['🔒','Proteção'],
 ['⏱️','Tempo'],['📊','Resultados'],['💰','Finanças'],['♿','Acessibilidade'],['👩🏽‍🏫','Professora'],['🌎','Mundo']
].map(([value,label])=>({value,label}));
export const emojiSearch=text=>String(text).normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
