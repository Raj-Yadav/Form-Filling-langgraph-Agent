"""Base tool wrapper for LangChain integration."""

from typing import Any, Dict, Optional, Type
from pydantic import BaseModel, Field
from langchain.tools import BaseTool as LangChainBaseTool
from loguru import logger


class ToolInputSchema(BaseModel):
    """Base schema for tool inputs."""
    pass


class BaseFormFillingTool(LangChainBaseTool):
    """Base class for form filling tools."""
    
    name: str = Field(..., description="Tool name")
    description: str = Field(..., description="Tool description")
    args_schema: Type[BaseModel] = ToolInputSchema
    
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        logger.info(f"Initialized tool: {self.name}")
    
    def _run(self, *args: Any, **kwargs: Any) -> Any:
        """Synchronous execution."""
        raise NotImplementedError("Subclasses must implement _run")
    
    async def _arun(self, *args: Any, **kwargs: Any) -> Any:
        """Asynchronous execution (preferred)."""
        raise NotImplementedError("Subclasses must implement _arun")
    
    def _handle_error(self, error: Exception) -> Dict[str, Any]:
        """Standardized error handling."""
        logger.error(f"Tool {self.name} error: {str(error)}")
        return {
            "success": False,
            "error": str(error),
            "tool": self.name
        }
