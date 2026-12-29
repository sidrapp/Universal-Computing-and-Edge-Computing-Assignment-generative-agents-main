import os

# DeepSeek chat API. Read the key from the environment; never store it in this file.
# Official OpenAI-compatible base: https://api.deepseek.com
openai_api_key = os.environ.get("DEEPSEEK_API_KEY", "")
openai_api_base = "https://api.deepseek.com"
chat_model = os.environ.get("DEEPSEEK_CHAT_MODEL", "deepseek-flash")
key_owner = os.environ.get("DEEPSEEK_KEY_OWNER", "user")

# DeepSeek has no public embeddings API, so memory retrieval uses a local model.
embedding_backend = "local"
embedding_model = os.environ.get(
    "LOCAL_EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"
)

maze_assets_loc = "../../environment/frontend_server/static_dirs/assets"
env_matrix = f"{maze_assets_loc}/the_ville/matrix"
env_visuals = f"{maze_assets_loc}/the_ville/visuals"

fs_storage = "../../environment/frontend_server/storage"
fs_temp_storage = "../../environment/frontend_server/temp_storage"

collision_block_id = "32125"

debug = True
