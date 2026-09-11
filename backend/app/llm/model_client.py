"""LLM 模型客户端 — 根据 LLM_PROVIDER 配置自动选择供应商"""
# from langchain_community.chat_models import ChatTongyi
from langchain_openai import ChatOpenAI
from app.config import settings

_llm = None     # 这个变量在整个模块中都可访问

def get_llm():
    '''获取LLM对象'''
    global _llm         # 声明要使用全局变量
    if _llm is None:
        _llm = _init_llm()      # 初始化llm
    return _llm

def _init_llm():
    '''初始化LLM对象'''
    common = {
        "temperature": settings.LLM_TEMPERATURE,
        "max_tokens": settings.LLM_MAX_TOKENS,
    }
    if settings.LLM_PROVIDER == "Tongyi":
        return ChatOpenAI(
            model_name=settings.LLM_MODEL,
            openai_api_key=settings.LLM_API_KEY,
            openai_api_base=settings.LLM_URL,
            **common,
        )
    elif settings.LLM_PROVIDER == "OpenAI":
        return ChatOpenAI(
            model_name=settings.LLM_MODEL,
            openai_api_key=settings.LLM_API_KEY,
            **common,
        )
    else:
        raise ValueError(f"不支持这个提供商：{settings.LLM_PROVIDER}")

class LLMClient:
    def __init__(self):
        self.llm = get_llm()

    async def generate(self, prompt: str) -> str:
        '''生成内容'''
        resp = await self.llm.ainvoke(prompt)
        return resp.content

    async def stream(self, prompt: str):
        async for chunk in self.llm.stream(prompt):
            yield chunk.content