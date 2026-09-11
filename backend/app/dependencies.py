"""依赖注入 — 从请求头解析 JWT Token 获取当前用户"""
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import jwt, JWTError
from app.config import settings
from app.models.user import User


# 实例化 Bearer 认证类      验证身份
security = HTTPBearer(auto_error=False)

async def get_current_user(credentials:HTTPAuthorizationCredentials=Depends(security)):
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录")
    # 提取 Bearer 后面的真实 token 字符串
    token = credentials.credentials
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=["HS256"])

        user_id = payload.get("sub")
        if user_id is None:
            raise HTTPException(status_code=401, detail="无效的认证凭证")
    except JWTError:
        raise HTTPException(status_code=401, detail="无效的认证凭证")
 
    # 根据 user_id 查询数据库用户，无结果返回 None （TortoiseORM的方法）
    user = await User.get_or_none(id=user_id)
    if not user:
        raise HTTPException(status_code=401, detail="用户不存在")
    
    return {"user_id": str(user.id), "username": user.username}