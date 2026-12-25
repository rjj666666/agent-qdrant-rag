from fastapi import FastAPI
from pydantic import BaseModel
from sentence_transformers import SentenceTransformer
import os

app = FastAPI()
# 指向你本地模型文件夹
model_path = os.path.abspath("./models/bge-base-zh-v1.5")
model = SentenceTransformer(model_path)

class EmbedReq(BaseModel):
    inputs: str | list[str]

@app.post("/embed")
def embed(req: EmbedReq):
    vecs = model.encode(req.inputs, normalize_embeddings=True)
    return {"embeddings": vecs.tolist()}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("emb_server:app", host="0.0.0.0", port=8080)
