# llm/zhipu_llm.py
from langchain_openai import ChatOpenAI
import openai
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_fixed
from config.settings import settings
from utils import logger

llm = ChatOpenAI(
    api_key=settings.OPENAI_API_KEY,
    base_url=settings.OPENAI_BASE_URL,
    model=settings.MODEL_NAME,
    temperature=settings.LLM_TEMPERATURE,
    timeout=30
)

@retry(
    stop=stop_after_attempt(2),
    wait=wait_fixed(2),
    retry=retry_if_exception_type((
        openai.APITimeoutError,
        openai.APIConnectionError,
    )),
    reraise=True
)
def invoke_llm(llm_instance, messages):
    """
    调用LLM，自带重试能力
    :param llm_instance: 传入llm实例（可以是bind_tools之后的）
    :param messages: langchain消息列表
    :return: LLM返回的消息对象
    """
    logger.info(f"开始调用LLM, 消息长度:{len(messages)}")
    resp = llm_instance.invoke(messages)
    logger.info("LLM调用成功")
    return resp


def safe_llm_invoke(messages, llm_instance=None):
    """
    对外暴露的安全调用入口
    ✅ llm_instance 不传，默认使用原始llm；传入就用传入的（用来支持bind_tools）
    """
    if llm_instance is None:
        llm_instance = llm
    try:
        return invoke_llm(llm_instance, messages)
    except openai.APITimeoutError:
        logger.error("LLM调用超时:大模型接口响应超时")
        raise Exception("大模型接口超时,请检查网络,稍后重试")
    except openai.APIConnectionError:
        logger.error("LLM网络连接失败:无法连接智谱接口")
        raise Exception("网络连接失败,请检查网络和API地址配置")
    except openai.AuthenticationError:
        logger.error("API Key校验失败")
        raise Exception("API密钥错误,请核对settings里面的KEY")
    except Exception as e:
        logger.error(f"LLM调用未知异常: {str(e)}", exc_info=True)
        raise Exception(f"AI服务异常: {str(e)}")


__all__ = ["llm", "safe_llm_invoke"]
