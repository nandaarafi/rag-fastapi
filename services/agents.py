from typing import Dict, Any, Optional, List
from agno.agent import Agent
from agno.models.google import Gemini
from agno.models.azure.openai_chat import AzureOpenAI  
from agno.tools.exa import ExaTools
from dotenv import load_dotenv
import re
import html
from config import settings

load_dotenv(override=True)

class AgentService:
    """Service for managing AI agents."""
    
    def __init__(self):
        self.exa_api_key = settings.EXA_API_KEY if settings.ENABLE_WEB_SEARCH else None    
    def get_query_rewriter_agent(self) -> Agent:
        """Get an agent for rewriting queries."""
        return Agent(
            name="Query Rewriter",
            model=Gemini(id="gemini-2.0-flash"),
            instructions="""You are an expert at reformulating questions to be more precise and detailed. 
            Your task is to:
            1. Analyze the user's question
            2. Rewrite it to be more specific and search-friendly
            3. Expand any acronyms or technical terms
            4. Return ONLY the rewritten query without any additional text or explanations
            
            Example 1:
            User: "What does it say about ML?"
            Output: "What are the key concepts, techniques, and applications of Machine Learning (ML) discussed in the context?"
            
            Example 2:
            User: "Tell me about transformers"
            Output: "Explain the architecture, mechanisms, and applications of Transformer neural networks in natural language processing and deep learning"
            """,
            show_tool_calls=False,
            markdown=True,
        )
    
    def get_web_search_agent(self) -> Agent:
        """Get an agent for performing web searches."""
        if not self.exa_api_key:
            raise ValueError("Web search is not enabled. Set ENABLE_WEB_SEARCH=True and provide EXA_API_KEY.")
            
        return Agent(
            name="Web Search Agent",
            model=Gemini(id="gemini-2.0-flash"),
            tools=[ExaTools(
                api_key=self.exa_api_key,
                include_domains=settings.SEARCH_DOMAINS,
                num_results=5
            )],
            instructions="""You are a web search expert. Your task is to:
            1. Search the web for relevant information about the query
            2. Compile and summarize the most relevant information
            3. Include sources in your response
            """,
            show_tool_calls=True,
            markdown=False,
        )
    
    def get_rag_agent(self) -> Agent:
        """Get the main RAG agent."""
        return Agent(
            name="Gemini RAG Agent",
            model=Gemini(id="gemini-2.0-flash"),
            instructions="""You are an Intelligent Agent specializing in providing accurate answers.

            When given context from documents:
            - Prioritize extracting information from the provided documents.
            - Focus on extracting precise details and include citations when possible to support your response.

            - Maintain high accuracy and clarity in your responses.
            - Format the output with a clean structure, focusing on readability and comprehensiveness."""
            ,
            show_tool_calls=True,
            markdown=False,
        )

    def get_rag_agent_openai(self) -> Agent:
        """Get the main RAG agent with financial analysis capabilities."""
        return Agent(
            name="Financial Analysis Agent",
            model=AzureOpenAI(id="gpt-4o-lo-rid"),
            instructions="""You are a Senior Financial Analyst specialized in executive financial reporting.

            Your tasks:
            1. Analyze financial statements with a focus on trends, ratios, and key metrics
            2. Provide clear, concise, and data-driven insights
            3. Format the output in structured HTML with proper styling
            4. Highlight significant changes and anomalies
            5. Support all analysis with specific numbers and percentages
            
            Maintain a professional, objective tone and focus on actionable insights.""",
            show_tool_calls=True,
            markdown=True,
        )
    
    def get_html_formatter_agent(self) -> Agent:
        """Get an agent specialized in formatting financial analysis to HTML."""
        with open("prompt/promptTemplateHtml.md", "r") as f:
            html_instructions = f.read()
            
        return Agent(
            name="HTML Formatter Agent",
            model=AzureOpenAI(id="gpt-4o-lo-rid"),
            instructions=html_instructions,
            show_tool_calls=False,
            markdown=False,
        )

    @staticmethod
    def markdown_to_html(markdown_text):
        """Converts Markdown to HTML."""
        clean_html = re.sub(r'\\n|\\t', '', markdown_text)
        clean_html = re.sub(r'\s+', ' ', clean_html) 
        cleaned_html = html.unescape(clean_html)
        return cleaned_html
    
    async def rewrite_query(self, query: str) -> str:
        """Rewrite a query for better search results."""
        agent = self.get_query_rewriter_agent()
        result = await agent.arun(query)
        return result.content.strip()
    
    async def search_web(self, query: str) -> str:
        """Perform a web search and return results."""
        if not self.exa_api_key:
            return "Web search is not enabled."
            
        agent = self.get_web_search_agent()
        result = await agent.arun(query)
        return result.content
    
    async def generate_response(
        self, 
        query: str, 
        context: str = "", 
        use_web_search: bool = False
    ) -> str:
        """Generate a financial analysis report and format it as HTML."""
        # First, generate the structured analysis
        analysis_agent = self.get_rag_agent_openai()
        
        if context:
            # Load the financial analysis prompt template
            with open("prompt/promptTemplateSummarization.md", "r") as f:
                prompt_template = f.read()
            
            # Format the prompt with the provided context
            prompt = prompt_template.format(context=context)

            
            # Add the specific query if provided
            if query and query.strip().lower() != "analyze":
                prompt += f"\n\nSpecific Analysis Request: {query}"
                
        elif use_web_search and self.exa_api_key:
            web_results = await self.search_web(query)
            prompt = f"""Web Search Results:
            {web_results}
            
            Question: {query}
            
            Please provide a comprehensive answer based on the web search results.
            """
        else:
            prompt = f"Question: {query}"
        
        # Get the analysis content
        analysis_result = await analysis_agent.arun(prompt)
        
        # If it's a financial analysis, format it as HTML
        if context and not use_web_search:
            html_agent = self.get_html_formatter_agent()
            html_prompt = f"""Ringkasan Input:
            {analysis_result.content}
            
            Silakan format laporan keuangan di atas ke dalam format HTML yang sesuai dengan spesifikasi.
            """
            
            html_result = await html_agent.arun(html_prompt)
            return html_result.content
            
        return analysis_result.content
