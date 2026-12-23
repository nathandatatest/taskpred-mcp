FROM python:3.13-slim
LABEL io.modelcontextprotocol.server.name="io.github.nathandatatest/taskpred"
LABEL org.opencontainers.image.source="https://github.com/nathandatatest/taskpred-mcp"
LABEL org.opencontainers.image.description="Zero-dependency MIT CLI and stdio MCP server for Taskpred."
LABEL org.opencontainers.image.licenses="MIT"
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir --no-deps .
USER nobody
ENTRYPOINT ["taskpred-mcp"]
