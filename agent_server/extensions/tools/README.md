# Custom tools

Put trusted Python modules in this directory. Each module must export a `TOOLS`
list containing LangChain tools. Call `POST /v1/reload` after saving a module.

Example:

```python
from langchain_core.tools import tool

@tool
def word_count(text: str) -> int:
    """Count whitespace-separated words."""
    return len(text.split())

TOOLS = [word_count]
```

Tool modules are executable Python code. Only place code here that you trust.
