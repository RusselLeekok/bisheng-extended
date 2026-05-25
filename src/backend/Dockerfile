# Stage 1: Build stage - install all dependencies
FROM dataelement/bisheng-backend:base.v8 AS builder

WORKDIR /app

COPY ./ ./

# 从 lockfile 安装所有依赖（可重复构建，去掉 --upgrade）
# 然后将 torch 替换为 CPU-only 版本，消除 CUDA 依赖
RUN uv pip install -r requirements.txt \
      --system \
      --no-cache-dir \
      --index-url https://pypi.tuna.tsinghua.edu.cn/simple && \
    pip install torch==2.11.0+cpu --index-url https://download.pytorch.org/whl/cpu --no-cache-dir --force-reinstall --no-deps && \
    rm -rf /usr/local/lib/python3.10/site-packages/nvidia && \
    uv cache clean


# Stage 2: Runtime stage
FROM dataelement/bisheng-backend:base.v8

WORKDIR /app

# 复制源码
COPY ./ ./

# 从 builder 复制已安装的 Python 包（CPU-only torch，无 CUDA）
COPY --from=builder /usr/local/lib/python3.10/site-packages /usr/local/lib/python3.10/site-packages

# 移除基础镜像层中残留的 nvidia CUDA 库
RUN rm -rf /usr/local/lib/python3.10/site-packages/nvidia

# patch langchain-openai lib. remove this when langchain-openai support reasoning_content
RUN patch --forward --batch -p1 < /app/bisheng/patches/langchain_openai.patch /usr/local/lib/python3.10/site-packages/langchain_openai/chat_models/base.py || \
    (patch --reverse --dry-run --batch -p1 < /app/bisheng/patches/langchain_openai.patch /usr/local/lib/python3.10/site-packages/langchain_openai/chat_models/base.py >/dev/null && \
     echo "langchain_openai.patch already applied")

CMD ["sh entrypoint.sh"]
