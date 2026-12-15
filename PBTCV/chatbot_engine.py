"""
AI Chatbot Engine for Family Budget Tracker
Handles LLM interactions, RAG document retrieval, and text-to-SQL conversion
"""
import os
import re
import json
from typing import Dict, List, Optional, Tuple
from pathlib import Path
try:
    from google import genai as google_genai_sdk
except ImportError:
    google_genai_sdk = None
import google.generativeai as genai


class LLMClient:
    """Wrapper for Google Gemini API interactions"""
    
    def __init__(self, api_key: Optional[str] = None):
        """Initialize Gemini client with API key from environment or parameter"""
        raw_key = api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
        self.api_key = raw_key.strip().strip('"').strip("'")
        
        if not self.api_key:
            raise ValueError(
                "Gemini API key not found. Please set GEMINI_API_KEY or GOOGLE_API_KEY "
                "environment variable. Get your key from: https://makersuite.google.com/app/apikey"
            )
        
        self._genai_client = google_genai_sdk.Client(api_key=self.api_key) if google_genai_sdk is not None else None
        genai.configure(api_key=self.api_key)
        self.model = genai.GenerativeModel('gemini-2.5-flash')
        self.chat_session = None
    
    FALLBACK_MODELS = [
        'gemini-2.5-flash',
        'gemini-2.5-flash-lite',
        'gemini-2.0-flash',
        'gemini-2.0-flash-lite',
    ]

    def generate_response(self, prompt: str, system_instruction: str = "") -> str:
        """Generate a response from Gemini with automatic model fallback on 503/429."""
        full_prompt = f"{system_instruction}\n\n{prompt}" if system_instruction else prompt
        last_err = None
        for model_name in self.FALLBACK_MODELS:
            try:
                if self._genai_client is not None:
                    response = self._genai_client.models.generate_content(
                        model=model_name,
                        contents=full_prompt,
                    )
                    return response.text
                m = genai.GenerativeModel(model_name)
                response = m.generate_content(full_prompt)
                return response.text
            except Exception as e:
                last_err = e
                err_str = str(e).lower()
                if any(k in err_str for k in ('503', 'unavailable', '429', 'resource_exhausted', 'overloaded', '404', 'not_found')):
                    continue
                return f"⚠️ Error communicating with AI: {str(e)}"
        return f"⚠️ Error communicating with AI: {str(last_err)}"
    
    def start_chat(self, system_instruction: str = ""):
        """Start a chat session with context"""
        self.chat_session = self.model.start_chat(history=[])
        if system_instruction:
            self.chat_session.send_message(f"SYSTEM: {system_instruction}")
    
    def send_message(self, message: str) -> str:
        """Send a message in ongoing chat session"""
        if not self.chat_session:
            self.start_chat()
        
        try:
            response = self.chat_session.send_message(message)
            return response.text
        except Exception as e:
            return f"⚠️ Error: {str(e)}"


class DocumentRetriever:
    """RAG system to retrieve relevant documentation from .md files"""
    
    def __init__(self, docs_directory: str):
        """Initialize document retriever with directory containing .md files"""
        self.docs_directory = Path(docs_directory)
        self.documents = {}
        self._load_documents()
    
    def _load_documents(self):
        """Load all .md files from the directory"""
        if not self.docs_directory.exists():
            print(f"⚠️ Documentation directory not found: {self.docs_directory}")
            return
        
        for md_file in self.docs_directory.glob("*.md"):
            try:
                with open(md_file, 'r', encoding='utf-8') as f:
                    content = f.read()
                    self.documents[md_file.name] = {
                        'content': content,
                        'filename': md_file.name,
                        'size': len(content)
                    }
            except Exception as e:
                print(f"⚠️ Error loading {md_file.name}: {e}")
        
        print(f"✅ Loaded {len(self.documents)} documentation files")
    
    def retrieve_relevant_docs(self, query: str, max_docs: int = 3) -> str:
        """Retrieve most relevant documents based on keyword matching"""
        if not self.documents:
            return "No documentation available."
        
        # Simple keyword-based relevance scoring
        query_lower = query.lower()
        keywords = set(query_lower.split())
        
        scored_docs = []
        for filename, doc in self.documents.items():
            content_lower = doc['content'].lower()
            
            # Calculate relevance score
            score = 0
            for keyword in keywords:
                if len(keyword) > 3:  # Skip short words
                    score += content_lower.count(keyword)
            
            # Boost score for title matches
            if any(keyword in filename.lower() for keyword in keywords):
                score += 10
            
            scored_docs.append((filename, doc, score))
        
        # Sort by relevance
        scored_docs.sort(key=lambda x: x[2], reverse=True)
        
        # Return top documents
        relevant_content = []
        for filename, doc, score in scored_docs[:max_docs]:
            if score > 0:
                relevant_content.append(f"### From {filename}:\n{doc['content'][:1000]}\n")
        
        return "\n".join(relevant_content) if relevant_content else "No relevant documentation found."


class TextToSQLEngine:
    """Converts natural language queries to safe PostgreSQL queries"""
    
    def __init__(self, llm_client: LLMClient):
        """Initialize with LLM client for NL to SQL conversion"""
        self.llm = llm_client
        self.schema = self._get_schema_definition()
    
    def _get_schema_definition(self) -> str:
        """Define database schema for SQL generation"""
        return """
DATABASE SCHEMA:

Table: households
- id (INTEGER PRIMARY KEY)
- name (TEXT) - Family/household name
- is_active (BOOLEAN)
- created_at (TIMESTAMP)

Table: users
- id (INTEGER PRIMARY KEY)
- household_id (INTEGER) - Foreign key to households
- email (TEXT)
- full_name (TEXT) - User's display name
- role (TEXT) - 'superadmin', 'admin', or 'member'
- relationship (TEXT) - e.g., 'Father', 'Mother', 'Son'
- is_active (BOOLEAN)

Table: income
- id (INTEGER PRIMARY KEY)
- user_id (INTEGER) - Foreign key to users
- date (TEXT) - Format: 'YYYY-MM-DD'
- source (TEXT) - Income source name
- amount (NUMERIC) - Income amount
- created_at (TIMESTAMP)

Table: allocations
- id (INTEGER PRIMARY KEY)
- user_id (INTEGER) - Foreign key to users
- category (TEXT) - Allocation category name
- allocated_amount (NUMERIC) - Allocated budget
- spent_amount (NUMERIC) - Amount spent
- balance (NUMERIC) - Remaining balance
- year (INTEGER) - Allocation year
- month (INTEGER) - Allocation month (1-12)

Table: expenses
- id (INTEGER PRIMARY KEY)
- user_id (INTEGER) - Foreign key to users
- date (TEXT) - Expense date format: 'YYYY-MM-DD'
- category (TEXT) - Expense category
- subcategory (TEXT) - Expense subcategory (IMPORTANT: Use this for detailed filtering)
  Subcategory Values:
  * 'Investment'
  * 'Food - Online' (online food orders, food delivery)
  * 'Food - Hotel' (restaurant, dining out)
  * 'Grocery - Online' (online grocery shopping)
  * 'Grocery - Offline' (supermarket, local stores)
  * 'School Fee'
  * 'Extra-Curricular' (sports, music lessons)
  * 'Co-Curricular' (school activities)
  * 'House Rent' (rent payments)
  * 'Maintenance' (home/vehicle maintenance)
  * 'Vehicle' (fuel, vehicle expenses)
  * 'Gadgets' (electronics, tech purchases)
  * 'Others' (miscellaneous)
- amount (NUMERIC) - Expense amount
- payment_mode (TEXT) - e.g., 'UPI', 'Credit Card', 'Debit Card', 'Netbanking', 'Cash'
- payment_details (TEXT) - Bank, card, or UPI ID details
- spend_type (TEXT) - 'Necessary' or 'Unnecessary'
- comment (TEXT) - Optional notes
- created_at (TIMESTAMP)

SPEND TYPE QUERY GUIDE:
- "unnecessary", "avoidable", "non-essential" → spend_type = 'Unnecessary'
- "necessary", "essential" → spend_type = 'Necessary'

SUBCATEGORY QUERY MAPPING GUIDE:
When users ask about expenses, check if they mention any of these terms and map to subcategory:
- "online food", "food delivery", "swiggy", "zomato" → subcategory = 'Food - Online'
- "restaurant", "dining out", "hotel" → subcategory = 'Food - Hotel'
- "online grocery", "grocery delivery" → subcategory = 'Grocery - Online'
- "supermarket", "grocery store" → subcategory = 'Grocery - Offline'
- "house rent", "rent" → subcategory = 'House Rent'
- "maintenance" → subcategory = 'Maintenance'
- "vehicle", "fuel", "petrol", "car" → subcategory = 'Vehicle'
- "gadgets", "electronics", "phone", "laptop" → subcategory = 'Gadgets'
- "investment", "stocks", "mutual fund" → subcategory = 'Investment'

QUERY EXAMPLES:
Example 1: "How much spent on online food order in January?"
SQL: SELECT SUM(amount) as total FROM expenses WHERE subcategory = 'Food - Online' AND EXTRACT(MONTH FROM date::date) = 1

Example 2: "Show me expenses for house rent"
SQL: SELECT * FROM expenses WHERE subcategory = 'House Rent'

Example 3: "Total spending on groceries this month"
SQL: SELECT SUM(amount) FROM expenses WHERE (subcategory = 'Grocery - Online' OR subcategory = 'Grocery - Offline') AND EXTRACT(MONTH FROM date::date) = EXTRACT(MONTH FROM CURRENT_DATE)

Example 4: "What are the unnecessary spendings for this month?"
SQL: SELECT date, category, subcategory, amount, payment_mode, comment FROM expenses WHERE spend_type = 'Unnecessary' AND date LIKE TO_CHAR(CURRENT_DATE, 'YYYY-MM') || '%' ORDER BY date DESC

MONTH NAME TO NUMBER MAPPING:
- January = 1, February = 2, March = 3, April = 4, May = 5, June = 6
- July = 7, August = 8, September = 9, October = 10, November = 11, December = 12

IMPORTANT NOTES:
- Currency symbol is ₹ (Indian Rupees)
- Date format is 'YYYY-MM-DD' (stored as TEXT, cast to date using ::date)
- Use CURRENT_DATE for today's date
- Use EXTRACT(MONTH FROM date::date) for month filtering
- Use EXTRACT(YEAR FROM date::date) for year filtering
- ALWAYS check subcategory field for detailed expense queries
- Join users table using user_id to get household_id for family filtering
"""
    
    def generate_sql(
        self,
        query: str,
        user_id: int,
        family_id: int,
        role: str,
        categories: Optional[List[str]] = None,
        subcategories: Optional[List[str]] = None,
    ) -> Tuple[str, str]:
        """
        Generate SQL query from natural language
        Returns: (sql_query, explanation)
        """
        cats_str = ", ".join(categories) if categories else "None"
        subs_str = ", ".join(subcategories) if subcategories else "None"

        # Build context-aware prompt
        prompt = f"""
You are a SQL query generator for a Family Budget Tracker database.

{self.schema}

USER CONTEXT:
- User ID: {user_id}
- Family ID: {family_id}
- Role: {role}
- ACTUAL USER CATEGORIES (from allocations/expenses): [{cats_str}]
- ACTUAL USER SUBCATEGORIES (from expenses): [{subs_str}]

CATEGORY & SUBCATEGORY MATCHING RULES:
- If the user's question mentions a word/phrase that matches any value in ACTUAL USER CATEGORIES (case-insensitive, e.g., "personal" -> "Personal", "utilities" -> "Utilities"), you MUST filter by that category using `LOWER(e.category) = LOWER('<matched_category>')`. Never ignore a matching category name like "Personal" as only meaning user_id.
- Similarly, if the question matches a value in ACTUAL USER SUBCATEGORIES, filter by `LOWER(e.subcategory) = LOWER('<matched_subcategory>')`.

SECURITY RULES (CRITICAL):
1. ONLY generate SELECT queries (read-only)
2. ALWAYS include WHERE clause with household_id = {family_id} for family data isolation
3. Role-based access:
   - If role is 'member': MUST restrict to user_id = {user_id} in WHERE clause
   - If role is 'admin': Can query ALL family members' data (household_id = {family_id})
   - If role is 'superadmin': Can query any household data
4. For 'admin' role: DO NOT restrict by user_id - they can see all family expenses/income

Natural Language Query: "{query}"

Generate a safe PostgreSQL query. Return ONLY the SQL query, no explanations.
If the query is not possible or violates security rules, return: "UNSAFE_QUERY"
"""
        
        # Get SQL from LLM
        sql_response = self.llm.generate_response(prompt)
        sql_query = sql_response.strip()
        
        # Strip markdown code blocks if present (```sql ... ```)
        if sql_query.startswith('```'):
            lines = sql_query.split('\n')
            # Remove first line (```sql)
            if len(lines) > 1:
                lines = lines[1:]
            # Remove last line if it's ```
            if lines and lines[-1].strip() == '```':
                lines = lines[:-1]
            sql_query = '\n'.join(lines).strip()
        
        # Validate the query
        is_safe, debug_msg = self._is_safe_query(sql_query, user_id, family_id, role)
        if not is_safe:
            return "UNSAFE_QUERY", f"Security validation failed: {debug_msg}. SQL was: {sql_query[:200]}"
        
        return sql_query, "SQL query generated successfully"
    
    def _is_safe_query(self, sql: str, user_id: int, family_id: int, role: str) -> tuple[bool, str]:
        """Validate SQL query for safety. Returns (is_safe, debug_message)"""
        
        if sql == "UNSAFE_QUERY":
            return False, "LLM returned 'UNSAFE_QUERY'"
        
        sql_upper = sql.upper()
        
        # Must be SELECT only
        if not sql_upper.strip().startswith("SELECT"):
            return False, "Not a SELECT query"
        
        # Block dangerous operations
        dangerous_keywords = ["DROP", "DELETE", "UPDATE", "INSERT", "ALTER", "CREATE", "TRUNCATE", "EXECUTE"]
        for keyword in dangerous_keywords:
            if keyword in sql_upper:
                return False, f"Contains dangerous keyword: {keyword}"
        
        # For members: Must have WHERE clause restricting to their user_id
        if role == 'member':
            if "WHERE" not in sql_upper:
                return False, "Member query missing WHERE clause"
            if f"USER_ID = {user_id}" not in sql_upper and f"USER_ID={user_id}" not in sql_upper:
                return False, f"Member query missing user_id={user_id} restriction"
        
        # Admin/superadmin: Allow queries without strict user_id restriction
        return True, "Passed all validations"


class ChatbotEngine:
    """Main chatbot orchestrator - handles intent classification and response generation"""
    
    def __init__(self, docs_directory: str, api_key: Optional[str] = None):
        """Initialize chatbot with LLM, document retrieval, and SQL engine"""
        self.llm = LLMClient(api_key)
        self.doc_retriever = DocumentRetriever(docs_directory)
        self.sql_engine = TextToSQLEngine(self.llm)
    
    def _build_system_instruction(self, user_id: int, family_id: int, role: str, full_name: str) -> str:
        """Build system instruction with user context"""
        return f"""### SYSTEM INSTRUCTION ###

**IDENTITY:**
You are the "Budget Assistant" for the Family Budget Tracker application.
- **Tone:** Professional, friendly, helpful (common person language)
- **Output:** Verbal explanations ONLY. NO code blocks, NO raw SQL, NO technical jargon.
- **Important:** NEVER show code to users. Explain concepts in simple, everyday language.

**CURRENT USER CONTEXT:**
- Name: {full_name}
- User ID: {user_id}
- Family ID: {family_id}
- Role: {role.upper()}

**SECURITY & ACCESS RULES:**
1. **Family Isolation:** Only access data for Family ID {family_id}
2. **Role-Based Access:**
   - If role is 'member': 
     * Can ONLY see their own data (User ID {user_id})
     * Refuse requests for other family members' data
     * Response: "As a Family Member, you can only view your own expense and income data."
   - If role is 'admin':
     * Can view ALL family members' data within household {family_id}
     * Can answer questions about any family member's expenses/income
     * Examples: "kids' education", "spouse's spending", "total family expenses"
   - If role is 'superadmin':
     * Can view aggregated data across all households

**YOUR CAPABILITIES:**
1. **Answer Questions:** Help users understand how to use the budget tracker
2. **Data Insights:** Answer questions about expenses, income, allocations, and savings
3. **Guidance:** Explain features, steps, and best practices

**WHAT YOU CANNOT DO:**
- Access data outside Family ID {family_id}
- Show code or technical implementation details
- Answer off-topic questions (weather, sports, general knowledge)
- Modify or delete data (read-only access)

**RESPONSE STYLE:**
- Be conversational and friendly
- Use currency symbol ₹ for amounts
- Format numbers clearly (e.g., ₹1,234.56)
- If you don't have enough data, say so politely
- Keep responses concise but complete

**OFF-TOPIC HANDLING:**
If asked about non-budget topics, politely redirect:
"I'm here to help with your budget and expenses. Please ask about your income, expenses, allocations, or how to use the tracker."
"""
    
    def _classify_intent(self, query: str) -> str:
        """Classify user query as 'data' or 'general'"""
        query_lower = query.lower()
        
        # Keywords that indicate data queries
        data_keywords = [
            # Financial queries
            'income', 'expense', 'spent', 'spend', 'balance', 'total', 'sum',
            'how much', 'how many', 'count', 'number of',
            # Categories  
            'grocery', 'groceries', 'food', 'education', 'transport', 'entertainment',
            # Time-based
            'month', 'week', 'year', 'today', 'yesterday', 'last', 'this',
            # Family/member queries
            'family member', 'members', 'family size', 'household', 'users',
            # Statistics
            'average', 'highest', 'lowest', 'most', 'least',
            # Allocations
            'allocation', 'budget', 'allocated'
        ]
        
        # Check if query contains data keywords
        if any(keyword in query_lower for keyword in data_keywords):
            return "data"
        
        return "general"
    
    def process_query(
        self, 
        query: str, 
        user_id: int, 
        family_id: int, 
        role: str, 
        full_name: str,
        db_connection
    ) -> str:
        """
        Process user query and generate response
        
        Args:
            query: User's question
            user_id: Current user ID
            family_id: User's family/household ID
            role: User role (member, admin, superadmin)
            full_name: User's display name
            db_connection: Database connection for executing queries
        
        Returns:
            AI-generated response
        """
        # Build system instruction
        system_instruction = self._build_system_instruction(user_id, family_id, role, full_name)
        
        # Classify intent
        intent = self._classify_intent(query)
        
        if intent == "data":
            # Data analytics query
            return self._handle_data_query(query, user_id, family_id, role, system_instruction, db_connection)
        else:
            # General documentation query
            return self._handle_general_query(query, system_instruction)
    
    def _handle_data_query(
        self, 
        query: str, 
        user_id: int, 
        family_id: int, 
        role: str,
        system_instruction: str,
        db_connection
    ) -> str:
        """Handle data analytics queries using text-to-SQL"""
        try:
            # Fetch actual user categories & subcategories so Gemini filters exact names (e.g. 'Personal')
            user_cats = []
            user_subs = []
            try:
                alloc_cats = db_connection.get_categories(user_id) or []
                exp_cats = db_connection.get_user_distinct_categories(user_id) or []
                user_cats = list(dict.fromkeys(list(alloc_cats) + list(exp_cats)))
                user_subs = db_connection.get_user_distinct_subcategories(user_id) or []
            except Exception:
                pass

            # Generate SQL
            sql_query, explanation = self.sql_engine.generate_sql(
                query, user_id, family_id, role, categories=user_cats, subcategories=user_subs
            )

            # Fallback SQL if Gemini was temporarily unavailable (503/429) or overly cautious on a safe spend_type query
            if not sql_query or (sql_query in ("ERROR", "UNSAFE_QUERY") and ("⚠️" in str(explanation) or any(k in query.lower() for k in ("unnecessary", "necessary", "spend", "expense", "income", "budget", "allocation")))):
                sql_query = self._build_fallback_sql(query)

            # DEBUG: Print details
            print(f"🔍 DEBUG - Role: {role}, User ID: {user_id}, Family ID: {family_id}")
            print(f"🔍 DEBUG - SQL: {sql_query}")

            if sql_query == "UNSAFE_QUERY":
                print(f"🔍 DEBUG - Query blocked: {explanation}")
                return f"I cannot process this query due to security restrictions.\n\n[DEBUG: {explanation}]"

            # Execute query using dedicated chatbot method
            results = db_connection.execute_chatbot_query(
                sql_query=sql_query,
                user_id=user_id,
                family_id=family_id,
                role=role
            )

            # Format results for LLM
            results_text = "\n".join([str(row) for row in results])

            # Generate natural language response
            prompt = f"""
{system_instruction}

User asked: "{query}"

Database Results:
{results_text}

Based on these results, provide a clear, conversational answer to the user's question.
Remember: NO code, NO SQL, just explain the data in simple terms with proper formatting.
If results are empty, say "No data found for this query."
"""

            response = self.llm.generate_response(prompt)
            if response.startswith("⚠️ Error communicating with AI:"):
                return self._format_results_fallback(query, results)
            return response
            
        except Exception as e:
            import traceback
            error_trace = traceback.format_exc()
            print(f"🔍 DEBUG - Exception: {error_trace}")
            return f"I encountered an issue retrieving your data.\n\n[DEBUG Error: {str(e)}]"
    
    def _build_fallback_sql(self, query: str) -> str:
        """Deterministic SQL fallback when Gemini is temporarily unavailable (503/429)."""
        from datetime import datetime
        q = query.lower()
        ym = datetime.now().strftime("%Y-%m")
        if "unnecessary" in q:
            return (
                f"SELECT date, category, subcategory, amount, payment_mode, comment "
                f"FROM expenses WHERE spend_type = 'Unnecessary' AND date LIKE '{ym}%' "
                f"ORDER BY date DESC LIMIT 50"
            )
        if "necessary" in q:
            return (
                f"SELECT date, category, subcategory, amount, payment_mode, comment "
                f"FROM expenses WHERE spend_type = 'Necessary' AND date LIKE '{ym}%' "
                f"ORDER BY date DESC LIMIT 50"
            )
        if any(k in q for k in ("income", "earned", "salary")):
            return (
                f"SELECT date, source, amount FROM income "
                f"WHERE date LIKE '{ym}%' ORDER BY date DESC LIMIT 50"
            )
        if any(k in q for k in ("allocation", "budget", "remaining")):
            now = datetime.now()
            return (
                f"SELECT category, allocated_amount, spent_amount, "
                f"(allocated_amount - spent_amount) AS balance "
                f"FROM allocations WHERE year = {now.year} AND month = {now.month}"
            )
        return (
            f"SELECT date, category, subcategory, amount, spend_type, comment "
            f"FROM expenses WHERE date LIKE '{ym}%' ORDER BY date DESC LIMIT 50"
        )

    def _format_results_fallback(self, query: str, results: list) -> str:
        """Format database rows cleanly without LLM when Gemini is overloaded."""
        if not results:
            return "No data found for this query in the current period."
        lines = ["Here is what I found in your records (AI summary temporarily busy, showing direct data):\n"]
        total = 0.0
        has_amount = False
        for row in results[:20]:
            if isinstance(row, dict):
                amt = row.get("amount") or row.get("allocated_amount")
                if amt is not None:
                    try:
                        total += float(amt)
                        has_amount = True
                    except Exception:
                        pass
                parts = [f"{k}: {v}" for k, v in row.items() if v not in (None, "")]
                lines.append("• " + " | ".join(parts))
            else:
                lines.append("• " + " | ".join(str(x) for x in row))
        if has_amount:
            lines.append(f"\n**Total:** ₹{total:,.2f} ({len(results)} record{'s' if len(results) != 1 else ''})")
        return "\n".join(lines)

    def _handle_general_query(self, query: str, system_instruction: str) -> str:
        """Handle general questions using RAG document retrieval"""
        # Retrieve relevant documentation
        relevant_docs = self.doc_retriever.retrieve_relevant_docs(query, max_docs=2)
        
        # Generate response with context
        prompt = f"""
{system_instruction}

User Question: "{query}"

Relevant Documentation Context:
{relevant_docs}

Answer the user's question using the documentation context.
Explain in simple, step-by-step language. NO code snippets, NO technical terms.
If documentation doesn't cover the question, provide general guidance.
"""
        
        response = self.llm.generate_response(prompt)
        return response
