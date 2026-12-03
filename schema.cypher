// Banana's schema. One statement per line; "banana schema" runs each through the client.
// Every statement says IF NOT EXISTS, so loading it twice changes nothing.
CREATE CONSTRAINT passage_id_unique IF NOT EXISTS FOR (p:Passage) REQUIRE p.id IS UNIQUE;
CREATE INDEX passage_ts IF NOT EXISTS FOR (p:Passage) ON (p.ts);
CREATE INDEX passage_status IF NOT EXISTS FOR (p:Passage) ON (p.status);
CREATE INDEX passage_source_file IF NOT EXISTS FOR (p:Passage) ON (p.source_file);
CREATE INDEX topic_name IF NOT EXISTS FOR (t:Topic) ON (t.name);
CREATE INDEX diary_ts IF NOT EXISTS FOR (d:DiaryEntry) ON (d.ts);
CREATE INDEX conversation_turn_turn_id IF NOT EXISTS FOR (t:ConversationTurn) ON (t.turn_id);
CREATE INDEX session_session_id IF NOT EXISTS FOR (s:Session) ON (s.session_id);
CREATE FULLTEXT INDEX passage_fulltext IF NOT EXISTS FOR (p:Passage) ON EACH [p.title, p.text] OPTIONS {indexConfig: {`fulltext.analyzer`: 'english'}};
CREATE VECTOR INDEX passage_embedding IF NOT EXISTS FOR (p:Passage) ON (p.embedding) OPTIONS {indexConfig: {`vector.dimensions`: 768, `vector.similarity_function`: 'cosine'}};
