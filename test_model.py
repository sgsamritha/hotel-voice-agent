from llama_cpp import Llama

llm = Llama(
    model_path="models/phi3-mini.gguf",
    n_ctx=2048,
    verbose=False
)

response = llm.create_chat_completion(
    messages=[
        {"role": "user", "content": "Say hello in one sentence."}
    ]
)

print(response["choices"][0]["message"]["content"])