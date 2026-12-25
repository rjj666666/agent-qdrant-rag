from db.base import SessionLocal
from db.crud.document_personal import list_personal_docs_by_kb

db = SessionLocal()
kb_id = "786b9ae5-72f4-45d9-8731-ade37b17da96"
owner_id = "u1"

docs = list_personal_docs_by_kb(db, kb_id, owner_id)
print("count:", len(docs))
for d in docs:
    print(d.file_name)
db.close()
