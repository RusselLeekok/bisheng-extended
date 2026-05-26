# Stage 1: Build stage - install all dependencies
FROM dataelement/bisheng-backend:base.v8 AS builder

WORKDIR /app

COPY ./ ./

# Install the locked dependencies, but keep CUDA-specific torch packages out of
# the release image. CPU torch is installed explicitly from the PyTorch CPU index.
RUN awk '!/^(torch|triton|cuda-|nvidia-)/ { print }' requirements.txt > /tmp/requirements-cpu.txt && \
    uv pip install -r /tmp/requirements-cpu.txt \
      --system \
      --no-cache-dir \
      --index-url https://pypi.tuna.tsinghua.edu.cn/simple && \
    pip install torch==2.11.0+cpu --index-url https://download.pytorch.org/whl/cpu --no-cache-dir --force-reinstall --no-deps && \
    rm -rf /usr/local/lib/python3.10/site-packages/nvidia && \
    uv cache clean


# Stage 2: Runtime stage
FROM dataelement/bisheng-backend:base.v8

WORKDIR /app

# Copy source code.
COPY ./ ./

# Copy installed Python packages from the builder stage.
COPY --from=builder /usr/local/lib/python3.10/site-packages /usr/local/lib/python3.10/site-packages

# Remove any CUDA libraries inherited from the base image.
RUN rm -rf /usr/local/lib/python3.10/site-packages/nvidia

# patch langchain-openai lib. remove this when langchain-openai support reasoning_content
RUN patch --forward --batch -p1 < /app/bisheng/patches/langchain_openai.patch /usr/local/lib/python3.10/site-packages/langchain_openai/chat_models/base.py || \
    (patch --reverse --dry-run --batch -p1 < /app/bisheng/patches/langchain_openai.patch /usr/local/lib/python3.10/site-packages/langchain_openai/chat_models/base.py >/dev/null && \
     echo "langchain_openai.patch already applied")

CMD ["sh", "entrypoint.sh"]
