from __future__ import annotations
import os
import logging
from typing import Any, Dict

from dotenv import load_dotenv
from tavily import TavilyClient

load_dotenv()

logger = logging.getLogger(__name__)


class WebSearchTool:
    def __init__(self):
        self.api_key = os.getenv("TAVILY_API_KEY")
        if not self.api_key:
            raise ValueError("TAVILY_API_KEY not found in .env")
        self.client = TavilyClient(api_key=self.api_key)

    def search_and_scrape(self, query: str, max_results: int = 3) -> Dict[str, Any]:
        """
        Searches the web using Tavily and returns structured results.
        """
        try:
            response = self.client.search(
                query=query,
                search_depth="basic",
                max_results=max_results,
                include_answer=True
            )

            result: Dict[str, Any] = {
                "query": query,
                "answer": response.get("answer", ""),
                "sources": [],
                "raw_response": response,
            }

            if response.get("answer"):
                result["sources"].append(
                    {
                        "type": "summary",
                        "title": "Web Summary",
                        "url": "",
                        "content": response["answer"],
                    }
                )

            for result_item in response.get("results", []):
                title = result_item.get("title", "Untitled Source")
                content = result_item.get("content", "")
                url = result_item.get("url", "")

                result["sources"].append(
                    {
                        "type": "source",
                        "title": title,
                        "url": url,
                        "content": content,
                    }
                )

            return result
        except Exception as e:
            logger.error(f"Tavily web search failed: {e}")
            raise


def scrape_page(query: str, max_results: int = 3) -> Dict[str, Any]:
    tool = WebSearchTool()
    return tool.search_and_scrape(query=query, max_results=max_results)
