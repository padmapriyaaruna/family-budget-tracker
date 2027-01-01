"""
Multi-User Database Layer for Family Budget Tracker
Handles all database operations with user authentication and data isolation
"""
import sqlite3
import hashlib
import secrets
import os
import psycopg2
from psycopg2.extras import RealDictCursor
import pandas as pd
from datetime import datetime
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

# Check if we should use PostgreSQL
DATABASE_URL = os.getenv('DATABASE_URL')
USE_POSTGRES = DATABASE_URL is not None


def _normalize_pg_urls(url):
    """Return (psycopg2_url, sqlalchemy_url) ensuring psycopg2 driver is always used."""
    if not url:
        return url, url
    base = url
    for prefix in ("postgresql+psycopg2://", "postgresql+psycopg://", "postgres://"):
        if base.startswith(prefix):
            base = "postgresql://" + base[len(prefix):]
            break
    sa_url = "postgresql+psycopg2://" + base[len("postgresql://"):] if base.startswith("postgresql://") else base
    return base, sa_url


PG_CONN_URL, SA_DATABASE_URL = _normalize_pg_urls(DATABASE_URL)

if USE_POSTGRES:
    print("🐘 PostgreSQL detected via DATABASE_URL")
else:
    print("📁 Using SQLite (local development)")

class MultiUserDB:
    """Manages multi-user database operations with role-based access control"""
    
    def __init__(self, db_path=None):
        """Initialize database connection"""
        self.use_postgres = USE_POSTGRES
        
        if USE_POSTGRES:
            # psycopg2 for regular queries
            self.conn = psycopg2.connect(PG_CONN_URL, cursor_factory=RealDictCursor, connect_timeout=10)
            self.conn.autocommit = False
            print("✅ Connected to PostgreSQL")
            
            # SQLAlchemy engine for pandas queries (fixes connection issues)
            self.engine = create_engine(
                SA_DATABASE_URL,
                poolclass=NullPool,  # No pooling for serverless
                connect_args={"sslmode": "require"}
            )
            print("✅ SQLAlchemy engine created for pandas queries")
            self.db_path = None
        else:
            if db_path is None:
                db_path = "/data/family_budget.db" if os.path.exists("/data") else os.path.join(os.path.dirname(__file__), "family_budget.db")
            self.db_path = db_path
            self.conn = sqlite3.connect(db_path, check_same_thread=False)
            self.conn.row_factory = sqlite3.Row
            self.engine = None  # No engine needed for SQLite
            print("✅ Connected to SQLite")
        
        self._initialize_tables()
    
    def _ensure_connection(self):
        """Ensure database connection is alive, reconnect if needed"""
        if self.use_postgres:
            try:
                cursor = self.conn.cursor()
                cursor.execute('SELECT 1')
                cursor.close()
            except:
                print("Connection lost, reconnecting...")
                import psycopg2
                from psycopg2.extras import RealDictCursor
                self.conn = psycopg2.connect(PG_CONN_URL, cursor_factory=RealDictCursor, connect_timeout=10)
                self.conn.autocommit = False
                print("✅ Reconnected to PostgreSQL")
    
    def _execute(self, cursor, query, params=None):
        """Helper method to execute queries with correct parameter syntax for the database type"""
        if self.use_postgres:
            # Convert ? placeholders to %s for PostgreSQL
            query = query.replace('?', '%s')
        
        # Try to execute with connection recovery
        try:
            if params:
                cursor.execute(query, params)
            else:
                cursor.execute(query)
        except Exception as e:
            error_msg = str(e)
            # Check if it's a connection error
            if 'closed' in error_msg.lower() or ('connection' in error_msg.lower() and 'unexpectedly' in error_msg.lower()):
                print(f"⚠️ Connection error detected: {error_msg[:100]}")
                print("🔄 Attempting to reconnect...")
                try:
                    # Reconnect based on database type
                    if self.use_postgres:
                        import psycopg2
                        from psycopg2.extras import RealDictCursor
                        self.conn = psycopg2.connect(self.db_path if self.db_path else PG_CONN_URL, cursor_factory=RealDictCursor, connect_timeout=10)
                        self.conn.autocommit = False
                        print("✅ Reconnected to PostgreSQL")
                    else:
                        import sqlite3
                        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
                        self.conn.row_factory = sqlite3.Row
                        print("✅ Reconnected to SQLite")
                    
                    # Get new cursor and retry query
                    cursor = self.conn.cursor()
                    if params:
                        cursor.execute(query, params)
                    else:
                        cursor.execute(query)
                    print("✅ Query executed successfully after reconnection")
                except Exception as reconnect_error:
                    print(f"❌ Reconnection failed: {reconnect_error}")
                    raise
            else:
                # Not a connection error, re-raise original
                raise
        
        return cursor
        
    def _initialize_tables(self):
        """Create tables if they don't exist"""
        cursor = self.conn.cursor()

        # Fast-path for PostgreSQL: skip 20+ DDL/migration round-trips if latest schema already exists
        if self.use_postgres:
            try:
                cursor.execute("""
                    SELECT
                        EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name = 'expenses' AND column_name = 'spend_type') AS has_exp,
                        EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name = 'pending_expenses' AND column_name = 'spend_type') AS has_pe,
                        EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'monthly_settlements') AS has_ms,
                        EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'telegram_link_tokens') AS has_tlt,
                        EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'banks') AS has_banks,
                        EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'bank_balance_adjustments') AS has_bba,
                        EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name = 'income' AND column_name = 'bank_id') AS has_inc_bank,
                        EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name = 'allocations' AND column_name = 'bank_id') AS has_alloc_bank,
                        EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'subcategories') AS has_subcategories,
                        EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = 'user_payment_details') AS has_upd
                """)
                row = cursor.fetchone()
                if (
                    row and row['has_exp'] and row['has_pe'] and row['has_ms'] and row['has_tlt']
                    and row['has_banks'] and row['has_bba'] and row['has_inc_bank'] and row['has_alloc_bank']
                    and row['has_subcategories'] and row['has_upd']
                ):
                    return
            except Exception:
                self.conn.rollback()
        
        # Detect if using PostgreSQL or SQLite
        id_type = "SERIAL PRIMARY KEY" if self.use_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
        bool_type = "BOOLEAN" if self.use_postgres else "INTEGER"
        text_type = "TEXT"
        
        # Households table (with is_active for super admin management)
        cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS households (
                id {id_type},
                name {text_type} NOT NULL,
                created_by INTEGER,
                is_active {bool_type} DEFAULT {'TRUE' if self.use_postgres else '1'},
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        
        # Users table (role can be: superadmin, admin, member)
        cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS users (
                id {id_type},
                household_id INTEGER,
                email {text_type} UNIQUE NOT NULL,
                password_hash {text_type} NOT NULL,
                full_name {text_type} NOT NULL,
                role {text_type} DEFAULT 'member',
                relationship {text_type},
                is_active {bool_type} DEFAULT {'TRUE' if self.use_postgres else '1'},
                invite_token {text_type} UNIQUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (household_id) REFERENCES households(id)
            )
        ''')
        
        # Check and add is_active column to households if it doesn't exist
        if not self.use_postgres:
            cursor.execute("PRAGMA table_info(households)")
            columns = [column[1] for column in cursor.fetchall()]
            if 'is_active' not in columns:
                cursor.execute('ALTER TABLE households ADD COLUMN is_active INTEGER DEFAULT 1')
                print("✅ Added is_active column to households table (SQLite)")
        else:
            # Postgres: Ensure is_active column exists
            try:
                # Postgres 9.6+ supports IF NOT EXISTS
                cursor.execute("ALTER TABLE households ADD COLUMN IF NOT EXISTS is_active BOOLEAN DEFAULT TRUE")
            except Exception as e:
                print(f"⚠️ Postgres is_active column check: {str(e)}")
        
        # Income table (with user_id)
        cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS income (
                id {id_type},
                user_id INTEGER NOT NULL,
                date {text_type} NOT NULL,
                source {text_type} NOT NULL,
                amount {'NUMERIC' if self.use_postgres else 'REAL'} NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        ''')
        
        # Allocations table (with user_id and period support)
        cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS allocations (
                id {id_type},
                user_id INTEGER NOT NULL,
                category {text_type} NOT NULL,
                allocated_amount {'NUMERIC' if self.use_postgres else 'REAL'} NOT NULL,
                spent_amount {'NUMERIC' if self.use_postgres else 'REAL'} DEFAULT 0,
                balance {'NUMERIC' if self.use_postgres else 'REAL'} NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id),
                UNIQUE(user_id, category)
            )
        ''')
        
        # Expenses table (with user_id)
        cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS expenses (
                id {id_type},
                user_id INTEGER NOT NULL,
                date {text_type} NOT NULL,
                category {text_type} NOT NULL,
                amount {'NUMERIC' if self.use_postgres else 'REAL'} NOT NULL,
                comment {text_type},
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        ''')
        
        # Savings table (with user_id)
        cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS savings (
                id {id_type},
                user_id INTEGER NOT NULL,
                date {text_type} NOT NULL,
                category {text_type} NOT NULL,
                amount {'NUMERIC' if self.use_postgres else 'REAL'} NOT NULL,
                notes {text_type},
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        ''')
        
        # Monthly settlements table (with user_id)
        cursor.execute(f'''
            CREATE TABLE IF NOT EXISTS monthly_settlements (
                id {id_type},
                user_id INTEGER NOT NULL,
                year INTEGER NOT NULL,
                month INTEGER NOT NULL,
                total_income {'NUMERIC' if self.use_postgres else 'REAL'} NOT NULL,
                total_expenses {'NUMERIC' if self.use_postgres else 'REAL'} NOT NULL,
                total_savings {'NUMERIC' if self.use_postgres else 'REAL'} NOT NULL,
                settled_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id),
                UNIQUE(user_id, year, month)
            )
        ''')
        
        self.conn.commit()
        
        # Run migrations to add period columns
        self._migrate_add_period_columns()
        
        # Run migration to add subcategory column
        self._migrate_add_subcategory_column()
        
        # Run migration to add payment columns
        self._migrate_add_payment_columns()
        
        # Run migration to add Telegram integration tables/columns
        self._migrate_telegram_tables()

        # Run migration to create/seed banks & bank balance adjustments
        self._init_bank_schema_and_seed()

        # Run migration to create/seed global subcategories & user-specific payment details
        self._init_subcategories_and_payment_details_seed()

        # Create super admin if it doesn't exist
        self._create_super_admin()
    
    def _migrate_add_period_columns(self):
        """Migrate existing tables to add year/month columns for period-based budgeting"""
        try:
            cursor = self.conn.cursor()
            from datetime import datetime
            current_year = datetime.now().year
            current_month = datetime.now().month
            
            # Check and add columns to allocations table
            if self.use_postgres:
                # PostgreSQL: Check if columns exist
                self._execute(cursor, """
                    SELECT column_name FROM information_schema.columns 
                    WHERE table_name = 'allocations' AND column_name IN ('year', 'month')
                """)
                existing_cols = [row['column_name'] for row in cursor.fetchall()]
                
                if 'year' not in existing_cols:
                    print("🔄 Adding year column to allocations table...")
                    self._execute(cursor, f'ALTER TABLE allocations ADD COLUMN year INTEGER DEFAULT {current_year}')
                    self._execute(cursor, f'UPDATE allocations SET year = {current_year} WHERE year IS NULL')
                    self._execute(cursor, 'ALTER TABLE allocations ALTER COLUMN year SET NOT NULL')
                
                if 'month' not in existing_cols:
                    print("🔄 Adding month column to allocations table...")
                    self._execute(cursor, f'ALTER TABLE allocations ADD COLUMN month INTEGER DEFAULT {current_month}')
                    self._execute(cursor, f'UPDATE allocations SET month = {current_month} WHERE month IS NULL')
                    self._execute(cursor, 'ALTER TABLE allocations ALTER COLUMN month SET NOT NULL')
                
                # Update constraint if columns were added
                if 'year' not in existing_cols or 'month' not in existing_cols:
                    print("🔄 Updating allocations UNIQUE constraint for period-based budgeting...")
                    # Drop old constraint and create new one
                    try:
                        self._execute(cursor, 'ALTER TABLE allocations DROP CONSTRAINT IF EXISTS allocations_user_id_category_key')
                        self._execute(cursor, 'ALTER TABLE allocations DROP CONSTRAINT IF EXISTS allocations_user_id_category_year_month_key')
                    except:
                        pass  # Constraint might not exist
                    self._execute(cursor, 'ALTER TABLE allocations ADD CONSTRAINT allocations_user_id_category_year_month_key UNIQUE(user_id, category, year, month)')
            else:
                # SQLite: Check if columns exist
                cursor.execute("PRAGMA table_info(allocations)")
                columns = [column[1] for column in cursor.fetchall()]
                
                if 'year' not in columns or 'month' not in columns:
                    print("🔄 Migrating allocations table to add period columns...")
                    # SQLite doesn't support dropping constraints, so we need to recreate the table
                    cursor.execute('''
                        CREATE TABLE IF NOT EXISTS allocations_new (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            user_id INTEGER NOT NULL,
                            category TEXT NOT NULL,
                            year INTEGER NOT NULL,
                            month INTEGER NOT NULL,
                            allocated_amount REAL NOT NULL,
                            spent_amount REAL DEFAULT 0,
                            balance REAL NOT NULL,
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                            FOREIGN KEY (user_id) REFERENCES users(id),
                            UNIQUE(user_id, category, year, month)
                        )
                    ''')
                    
                    # Copy data with default year/month
                    cursor.execute(f'''
                        INSERT INTO allocations_new (id, user_id, category, year, month, allocated_amount, spent_amount, balance, created_at, updated_at)
                        SELECT id, user_id, category, {current_year}, {current_month}, allocated_amount, spent_amount, balance, created_at, updated_at
                        FROM allocations
                    ''')
                    
                    # Replace old table
                    cursor.execute('DROP TABLE allocations')
                    cursor.execute('ALTER TABLE allocations_new RENAME TO allocations')
                    print("✅ Migrated allocations table successfully")
            
            # Check and add columns to expenses table
            if self.use_postgres:
                self._execute(cursor, """
                    SELECT column_name FROM information_schema.columns 
                    WHERE table_name = 'expenses' AND column_name IN ('year', 'month')
                """)
                existing_cols = [row['column_name'] for row in cursor.fetchall()]
                
                if 'year' not in existing_cols:
                    print("🔄 Adding year column to expenses table...")
                    self._execute(cursor, f'ALTER TABLE expenses ADD COLUMN year INTEGER DEFAULT {current_year}')
                    self._execute(cursor, f'UPDATE expenses SET year = {current_year} WHERE year IS NULL')
                    self._execute(cursor, 'ALTER TABLE expenses ALTER COLUMN year SET NOT NULL')
                
                if 'month' not in existing_cols:
                    print("🔄 Adding month column to expenses table...")
                    self._execute(cursor, f'ALTER TABLE expenses ADD COLUMN month INTEGER DEFAULT {current_month}')
                    self._execute(cursor, f'UPDATE expenses SET month = {current_month} WHERE month IS NULL')
                    self._execute(cursor, 'ALTER TABLE expenses ALTER COLUMN month SET NOT NULL')
            else:
                # SQLite: Check if columns exist
                cursor.execute("PRAGMA table_info(expenses)")
                columns = [column[1] for column in cursor.fetchall()]
                
                if 'year' not in columns or 'month' not in columns:
                    print("🔄 Migrating expenses table to add period columns...")
                    cursor.execute('''
                        CREATE TABLE IF NOT EXISTS expenses_new (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            user_id INTEGER NOT NULL,
                            year INTEGER NOT NULL,
                            month INTEGER NOT NULL,
                            date TEXT NOT NULL,
                            category TEXT NOT NULL,
                            amount REAL NOT NULL,
                            comment TEXT,
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                            FOREIGN KEY (user_id) REFERENCES users(id)
                        )
                    ''')
                    
                    # Copy data with default year/month
                    cursor.execute(f'''
                        INSERT INTO expenses_new (id, user_id, year, month, date, category, amount, comment, created_at, updated_at)
                        SELECT id, user_id, {current_year}, {current_month}, date, category, amount, comment, created_at, updated_at
                        FROM expenses
                    ''')
                    
                    # Replace old table
                    cursor.execute('DROP TABLE expenses')
                    cursor.execute('ALTER TABLE expenses_new RENAME TO expenses')
                    print("✅ Migrated expenses table successfully")
            
            self.conn.commit()
            print("✅ Period columns migration completed successfully")
            
        except Exception as e:
            print(f"⚠️ Migration error (might be already migrated): {str(e)}")
            self.conn.rollback()
    
    def _migrate_add_subcategory_column(self):
        """Add subcategory column to expenses table if it doesn't exist"""
        try:
            cursor = self.conn.cursor()
            
            if self.use_postgres:
                # PostgreSQL: Check if column exists
                self._execute(cursor, """
                    SELECT column_name FROM information_schema.columns 
                    WHERE table_name = 'expenses' AND column_name = 'subcategory'
                """)
                existing_cols = [row['column_name'] for row in cursor.fetchall()]
                
                if 'subcategory' not in existing_cols:
                    print("🔄 Adding subcategory column to expenses table...")
                    self._execute(cursor, 'ALTER TABLE expenses ADD COLUMN subcategory TEXT')
                    print("✅ Added subcategory column to expenses table")
            else:
                # SQLite: Check if column exists
                cursor.execute("PRAGMA table_info(expenses)")
                columns = [column[1] for column in cursor.fetchall()]
                
                if 'subcategory' not in columns:
                    print("🔄 Adding subcategory column to expenses table...")
                    cursor.execute('ALTER TABLE expenses ADD COLUMN subcategory TEXT')
                    print("✅ Added subcategory column to expenses table")
            
            self.conn.commit()
            print("✅ Subcategory column migration completed successfully")
            
        except Exception as e:
            print(f"⚠️ Subcategory migration error (might be already migrated): {str(e)}")
            self.conn.rollback()
    
    def _migrate_add_payment_columns(self):
        """Add payment_mode, payment_details, and spend_type columns to expenses table if they don't exist"""
        try:
            cursor = self.conn.cursor()
            
            if self.use_postgres:
                # PostgreSQL: Check if columns exist
                self._execute(cursor, """
                    SELECT column_name FROM information_schema.columns 
                    WHERE table_name = 'expenses' AND column_name IN ('payment_mode', 'payment_details', 'spend_type')
                """)
                existing_cols = [row['column_name'] for row in cursor.fetchall()]
                
                if 'payment_mode' not in existing_cols:
                    print("🔄 Adding payment_mode column to expenses table...")
                    self._execute(cursor, 'ALTER TABLE expenses ADD COLUMN payment_mode TEXT')
                    print("✅ Added payment_mode column to expenses table")
                
                if 'payment_details' not in existing_cols:
                    print("🔄 Adding payment_details column to expenses table...")
                    self._execute(cursor, 'ALTER TABLE expenses ADD COLUMN payment_details TEXT')
                    print("✅ Added payment_details column to expenses table")

                if 'spend_type' not in existing_cols:
                    print("🔄 Adding spend_type column to expenses table...")
                    self._execute(cursor, 'ALTER TABLE expenses ADD COLUMN spend_type TEXT')
                    print("✅ Added spend_type column to expenses table")
            else:
                # SQLite: Check if columns exist
                cursor.execute("PRAGMA table_info(expenses)")
                columns = [column[1] for column in cursor.fetchall()]
                
                if 'payment_mode' not in columns:
                    print("🔄 Adding payment_mode column to expenses table...")
                    cursor.execute('ALTER TABLE expenses ADD COLUMN payment_mode TEXT')
                    print("✅ Added payment_mode column to expenses table")
                
                if 'payment_details' not in columns:
                    print("🔄 Adding payment_details column to expenses table...")
                    cursor.execute('ALTER TABLE expenses ADD COLUMN payment_details TEXT')
                    print("✅ Added payment_details column to expenses table")

                if 'spend_type' not in columns:
                    print("🔄 Adding spend_type column to expenses table...")
                    cursor.execute('ALTER TABLE expenses ADD COLUMN spend_type TEXT')
                    print("✅ Added spend_type column to expenses table")
            
            self.conn.commit()
            print("✅ Payment columns migration completed successfully")
            
        except Exception as e:
            print(f"⚠️ Payment columns migration error (might be already migrated): {str(e)}")
            self.conn.rollback()
    
    # ==================== AUTHENTICATION & USER MANAGEMENT ====================
    
    def _hash_password(self, password):
        """Hash password using SHA256"""
        return hashlib.sha256(password.encode()).hexdigest()
    
    def _create_super_admin(self):
        """Create super admin user if it doesn't exist"""
        try:
            cursor = self.conn.cursor()
            
            # Check if super admin exists
            self._execute(cursor, "SELECT id FROM users WHERE email = 'superadmin' AND role = 'superadmin'")
            if cursor.fetchone():
                return  # Super admin already exists
            
            # Get password from environment or use default
            superadmin_password = os.getenv('SUPERADMIN_PASSWORD', 'superuser')
            password_hash = self._hash_password(superadmin_password)
            
            # Create super admin (household_id is NULL)
            # Use ? placeholder - it will be auto-converted to %s for PostgreSQL
            is_active_value = True if self.use_postgres else 1
            self._execute(cursor, '''
                INSERT INTO users (household_id, email, password_hash, full_name, role, relationship, is_active)
                VALUES (NULL, 'superadmin', ?, 'Super Administrator', 'superadmin', NULL, ?)
            ''', (password_hash, is_active_value))
            
            self.conn.commit()
            print("✅ Super admin created successfully")
        except Exception as e:
            print(f"❌ Error creating super admin: {str(e)}")
            # Don't fail if super admin already exists
    
    def create_admin_user(self, email, password, full_name, household_name):
        """Create admin user and household"""
        try:
            cursor = self.conn.cursor()
            
            # Create household
            cursor.execute(
                'INSERT INTO households (name) VALUES (?)',
                (household_name,)
            )
            household_id = cursor.lastrowid
            
            # Create admin user
            password_hash = self._hash_password(password)
            cursor.execute('''
                INSERT INTO users (household_id, email, password_hash, full_name, role, relationship)
                VALUES (?, ?, ?, ?, 'admin', 'self')
            ''', (household_id, email, password_hash, full_name))
            
            user_id = cursor.lastrowid
            
            # Update household created_by
            cursor.execute('UPDATE households SET created_by = ? WHERE id = ?', (user_id, household_id))
            
            self.conn.commit()
            return (True, user_id, "Admin account created successfully!")
        except sqlite3.IntegrityError:
            return (False, None, "Email already exists!")
        except Exception as e:
            print(f"Error creating admin: {str(e)}")
            self.conn.rollback()
            return (False, None, f"Error: {str(e)}")
    
    def authenticate_user(self, email, password):
        """Authenticate user and return user info"""
        try:
            # Ensure connection is alive
            self._ensure_connection()
            
            cursor = self.conn.cursor()
            password_hash = self._hash_password(password)
            
            print(f"DEBUG: Authenticating user: {email}")
            print(f"DEBUG: Password hash: {password_hash}")
            
            self._execute(cursor, '''
                SELECT id, household_id, email, full_name, role, relationship, is_active
                FROM users
                WHERE email = ? AND password_hash = ?
            ''', (email, password_hash))
            
            user = cursor.fetchone()
            
            print(f"DEBUG: Query result: {user}")
            
            if user:
                print(f"DEBUG: User found - is_active: {user['is_active']} (type: {type(user['is_active'])})")
                if user['is_active']:
                    print(f"DEBUG: User is active, authentication successful")
                    return (True, dict(user))
                else:
                    print(f"DEBUG: User is inactive")
                    return (False, None)
            else:
                print(f"DEBUG: No user found with email and password")
                return (False, None)
        except Exception as e:
            print(f"Authentication error: {str(e)}")
            import traceback
            traceback.print_exc()
            return (False, None)
    
    def generate_invite_token(self):
        """Generate unique invite token"""
        return secrets.token_urlsafe(32)
    
    def create_member(self, household_id, email, full_name, relationship, created_by_admin_id):
        """Create a new family member and generate invite token"""
        try:
            cursor = self.conn.cursor()
            
            # Generate temporary password and invite token
            temp_password = secrets.token_urlsafe(16)
            password_hash = self._hash_password(temp_password)
            invite_token = self.generate_invite_token()
            
            # Create member with appropriate method for database type
            if self.use_postgres:
                self._execute(cursor, '''
                    INSERT INTO users (household_id, email, password_hash, full_name, role, relationship, invite_token)
                    VALUES (?, ?, ?, ?, 'member', ?, ?)
                    RETURNING id
                ''', (household_id, email, password_hash, full_name, relationship, invite_token))
                member_id = cursor.fetchone()['id']
            else:
                self._execute(cursor, '''
                    INSERT INTO users (household_id, email, password_hash, full_name, role, relationship, invite_token)
                    VALUES (?, ?, ?, ?, 'member', ?, ?)
                ''', (household_id, email, password_hash, full_name, relationship, invite_token))
                member_id = cursor.lastrowid
            
            self.conn.commit()
            
            return (True, member_id, invite_token)
        except Exception as e:
            error_msg = str(e)
            print(f"Error creating member: {error_msg}")
            self.conn.rollback()
            # Check if it's a unique constraint violation (email already exists)
            if 'unique' in error_msg.lower() or 'duplicate' in error_msg.lower():
                if 'email' in error_msg.lower():
                    return (False, "DUPLICATE_EMAIL", None)
                return (False, "DUPLICATE_ENTRY", None)
            else:
                # Other error - log it
                import traceback
                traceback.print_exc()
                return (False, "ERROR", None)
    
    def accept_invite(self, invite_token, new_password):
        """Accept invite and set new password"""
        try:
            cursor = self.conn.cursor()
            
            # Find user by invite token
            self._execute(cursor, 'SELECT id FROM users WHERE invite_token = ?', (invite_token,))
            user = cursor.fetchone()
            
            if not user:
                return (False, "Invalid invite token")
            
            # Update password and clear invite token
            password_hash = self._hash_password(new_password)
            self._execute(cursor, '''
                UPDATE users 
                SET password_hash = ?, invite_token = NULL
                WHERE id = ?
            ''', (password_hash, user['id']))
            
            self.conn.commit()
            return (True, "Password set successfully! You can now login.")
        except Exception as e:
            print(f"Error accepting invite: {str(e)}")
            import traceback
            traceback.print_exc()
            self.conn.rollback()
            return (False, f"Error: {str(e)}")
    
    def get_household_members(self, household_id):
        """Get all members of a household"""
        try:
            # Use appropriate parameter placeholder
            param_placeholder = '%s' if self.use_postgres else '?'
            query = f'''
                SELECT id, email, full_name, role, relationship, is_active, 
                       invite_token, invite_token IS NOT NULL as pending_invite
                FROM users
                WHERE household_id = {param_placeholder}
                ORDER BY role DESC, full_name
            '''
            # Use engine for pandas queries if PostgreSQL
            conn_to_use = self.engine if (self.use_postgres and self.engine) else self.conn
            df = pd.read_sql_query(query, conn_to_use, params=(household_id,))
            print(f"DEBUG: get_household_members returned {len(df)} rows for household {household_id}")
            return df
        except Exception as e:
            print(f"Error fetching members: {str(e)}")
            import traceback
            traceback.print_exc()
            return pd.DataFrame()
    
    def get_user_by_id(self, user_id):
        """Get user details by ID"""
        try:
            cursor = self.conn.cursor()
            self._execute(cursor, '''
                SELECT id, household_id, email, full_name, role, relationship, is_active
                FROM users
                WHERE id = ?
            ''', (user_id,))
            user = cursor.fetchone()
            return dict(user) if user else None
        except Exception as e:
            print(f"Error fetching user: {str(e)}")
            return None
    
    def deactivate_member(self, member_id):
        """Deactivate a family member"""
        try:
            cursor = self.conn.cursor()
            cursor.execute('UPDATE users SET is_active = 0 WHERE id = ?', (member_id,))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error deactivating member: {str(e)}")
            return False
    
    def delete_member(self, member_id):
        """
        Completely delete a member and all their data
        This invalidates their invite token and removes all associated records
        """
        try:
            cursor = self.conn.cursor()
            
            # Delete all member's financial data
            self._execute(cursor, 'DELETE FROM expenses WHERE user_id = ?', (member_id,))
            self._execute(cursor, 'DELETE FROM allocations WHERE user_id = ?', (member_id,))
            self._execute(cursor, 'DELETE FROM income WHERE user_id = ?', (member_id,))
            self._execute(cursor, 'DELETE FROM monthly_settlements WHERE user_id = ?', (member_id,))
            
            # Finally, delete the user account (this also invalidates the invite token)
            self._execute(cursor, 'DELETE FROM users WHERE id = ? AND role != ?', (member_id, 'admin'))
            
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error deleting member: {str(e)}")
            import traceback
            traceback.print_exc()
            self.conn.rollback()
            return False
    
    # ==================== SUPER ADMIN METHODS ====================
    
    def get_all_households(self):
        """Get all households (for super admin)"""
        try:
            query = '''
                SELECT h.id, h.name, h.is_active, h.created_at,
                       u.full_name as admin_name, u.email as admin_email,
                       COUNT(DISTINCT m.id) as member_count
                FROM households h
                LEFT JOIN users u ON h.created_by = u.id
                LEFT JOIN users m ON m.household_id = h.id
                GROUP BY h.id, h.name, h.is_active, h.created_at, u.full_name, u.email
                ORDER BY h.created_at DESC
            '''
            # Use engine for pandas queries if PostgreSQL
            conn_to_use = self.engine if (self.use_postgres and self.engine) else self.conn
            df = pd.read_sql_query(query, conn_to_use)
            print(f"DEBUG: get_all_households returned {len(df)} rows")
            if not df.empty:
                print(f"DEBUG: First row: {df.iloc[0].to_dict()}")
            return df
        except Exception as e:
            print(f"Error fetching households: {str(e)}")
            import traceback
            traceback.print_exc()
            return pd.DataFrame()
    
    def create_household_with_admin(self, household_name, admin_email, admin_name):
        """Super admin creates a new household with a family admin (using invite token)"""
        cursor = None
        try:
            # Ensure connection is alive
            self._ensure_connection()
            cursor = self.conn.cursor()
            
            # Check if email already exists
            self._execute(cursor, 'SELECT id FROM users WHERE email = ?', (admin_email,))
            if cursor.fetchone():
                if cursor:
                    cursor.close()
                return (False, None, None, "Email already exists")
            
            # Create household - use RETURNING for PostgreSQL
            is_active_value = True if self.use_postgres else 1
            if self.use_postgres:
                self._execute(cursor, 'INSERT INTO households (name, is_active) VALUES (?, ?) RETURNING id', (household_name, is_active_value))
                household_id = cursor.fetchone()['id']
            else:
                self._execute(cursor, 'INSERT INTO households (name, is_active) VALUES (?, ?)', (household_name, is_active_value))
                household_id = cursor.lastrowid
           
            # Generate invite token for admin
            invite_token = self.generate_invite_token()
            
            # Generate temporary password (will be replaced when admin uses invite token)
            temp_password = secrets.token_urlsafe(16)
            password_hash = self._hash_password(temp_password)
            
            # Create admin user with invite token - use RETURNING for PostgreSQL
            if self.use_postgres:
                self._execute(cursor, '''
                    INSERT INTO users (household_id, email, password_hash, full_name, role, relationship, is_active, invite_token)
                    VALUES (?, ?, ?, ?, 'admin', 'self', ?, ?)
                    RETURNING id
                ''', (household_id, admin_email, password_hash, admin_name, is_active_value, invite_token))
                admin_id = cursor.fetchone()['id']
            else:
                self._execute(cursor, '''
                    INSERT INTO users (household_id, email, password_hash, full_name, role, relationship, is_active, invite_token)
                    VALUES (?, ?, ?, ?, 'admin', 'self', ?, ?)
                ''', (household_id, admin_email, password_hash, admin_name, is_active_value, invite_token))
                admin_id = cursor.lastrowid
            
            # Update household created_by
            self._execute(cursor, 'UPDATE households SET created_by = ? WHERE id = ?', (admin_id, household_id))
            
            self.conn.commit()
            
            if cursor:
                cursor.close()
                
            return (True, household_id, invite_token, f"Household '{household_name}' created successfully")
        except Exception as e:
            if self.conn:
                self.conn.rollback()
            print(f"Error creating household: {str(e)}")
            import traceback
            traceback.print_exc()
            if cursor:
                try:
                    cursor.close()
                except:
                    pass
            return (False, None, None, str(e))
    
    def toggle_household_status(self, household_id):
        """Enable/disable a household"""
        try:
            cursor = self.conn.cursor()
            # For PostgreSQL, need to handle boolean vs integer
            if self.use_postgres:
                self._execute(cursor, 'UPDATE households SET is_active = CASE WHEN is_active = TRUE THEN FALSE ELSE TRUE END WHERE id = ?', (household_id,))
            else:
                self._execute(cursor, 'UPDATE households SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END WHERE id = ?', (household_id,))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error toggling household status: {str(e)}")
            return False
    
    def delete_household(self, household_id):
        """Delete a household and all its users/data (super admin only)"""
        try:
            cursor = self.conn.cursor()
            
            # Get all users in the household
            self._execute(cursor, 'SELECT id FROM users WHERE household_id = ?', (household_id,))
            user_ids = [row['id'] for row in cursor.fetchall()]
            
            # Delete all user data
            for user_id in user_ids:
                self._execute(cursor, 'DELETE FROM expenses WHERE user_id = ?', (user_id,))
                self._execute(cursor, 'DELETE FROM allocations WHERE user_id = ?', (user_id,))
                self._execute(cursor, 'DELETE FROM income WHERE user_id = ?', (user_id,))
                self._execute(cursor, 'DELETE FROM monthly_settlements WHERE user_id = ?', (user_id,))
            
            # Delete users and household
            self._execute(cursor, 'DELETE FROM users WHERE household_id = ?', (household_id,))
            self._execute(cursor, 'DELETE FROM households WHERE id = ?', (household_id,))
            
            self.conn.commit()
            return (True, "Household deleted successfully")
        except Exception as e:
            self.conn.rollback()
            print(f"Error deleting household: {str(e)}")
            return (False, str(e))
    
    def get_household_members_for_admin(self, household_id):
        """Get all members of a household (for super admin view)"""
        try:
            cursor = self.conn.cursor()
            self._execute(cursor, '''
                SELECT id, email, full_name, role, relationship, is_active, created_at
                FROM users
                WHERE household_id = ?
                ORDER BY role DESC, full_name
            ''', (household_id,))
            
            members = cursor.fetchall()
            return [dict(member) for member in members]
        except Exception as e:
            print(f"Error fetching household members: {str(e)}")
            import traceback
            traceback.print_exc()
            return []
    
    def get_all_users_super_admin(self):
        """Get all users across all households (for super admin)"""
        try:
            query = '''
                SELECT u.id, u.email, u.full_name, u.role, u.is_active,
                       u.household_id, h.name as household_name, u.created_at
                FROM users u
                LEFT JOIN households h ON u.household_id = h.id
                WHERE u.role != 'superadmin'
                ORDER BY h.name, u.role DESC, u.full_name
            '''
            # Use engine for pandas queries if PostgreSQL
            conn_to_use = self.engine if (self.use_postgres and self.engine) else self.conn
            df = pd.read_sql_query(query, conn_to_use)
            print(f"DEBUG: get_all_users_super_admin returned {len(df)} rows")
            if not df.empty:
                print(f"DEBUG: First row: {df.iloc[0].to_dict()}")
            return df
        except Exception as e:
            print(f"Error fetching users: {str(e)}")
            import traceback
            traceback.print_exc()
            return pd.DataFrame()
    
    def get_system_statistics(self):
        """Get system-wide statistics (for super admin)"""
        try:
            cursor = self.conn.cursor()
            
            stats = {}
            
            # Total households
            self._execute(cursor, 'SELECT COUNT(*) as count FROM households')
            stats['total_households'] = cursor.fetchone()['count']
            
            # Active households  
            is_active_value = True if self.use_postgres else 1
            self._execute(cursor, 'SELECT COUNT(*) as count FROM households WHERE is_active = ?', (is_active_value,))
            stats['active_households'] = cursor.fetchone()['count']
            
            # Total users (excluding super admin)
            self._execute(cursor, "SELECT COUNT(*) as count FROM users WHERE role != 'superadmin'")
            stats['total_users'] = cursor.fetchone()['count']
            
            # Total admins
            self._execute(cursor, "SELECT COUNT(*) as count FROM users WHERE role = 'admin'")
            stats['total_admins'] = cursor.fetchone()['count']
            
            # Total members
            self._execute(cursor, "SELECT COUNT(*) as count FROM users WHERE role = 'member'")
            stats['total_members'] = cursor.fetchone()['count']
            
            return stats
        except Exception as e:
            print(f"Error getting statistics: {str(e)}")
            return {}
    
    def promote_member_to_admin(self, user_id, household_id):
        """Promote a member to family admin (super admin only)"""
        try:
            cursor = self.conn.cursor()
            
            # Update user role to admin
            self._execute(cursor, '''
                UPDATE users 
                SET role = 'admin', relationship = 'self'
                WHERE id = ? AND household_id = ?
            ''', (user_id, household_id))
            
            # Update household created_by if needed
            self._execute(cursor, 'SELECT created_by FROM households WHERE id = ?', (household_id,))
            result = cursor.fetchone()
            if result and not result['created_by']:
                self._execute(cursor, 'UPDATE households SET created_by = ? WHERE id = ?', (user_id, household_id))
            
            self.conn.commit()
            return (True, "User promoted to family admin successfully")
        except Exception as e:
            self.conn.rollback()
            print(f"Error promoting user: {str(e)}")
            return (False, str(e))
    
    def demote_admin_to_member(self, user_id, household_id):
        """Demote an admin to member role (enforces at-least-one-admin rule)"""
        try:
            cursor = self.conn.cursor()
            
            # Count current admins in household
            is_active_value = True if self.use_postgres else 1
            self._execute(cursor, 
                "SELECT COUNT(*) as count FROM users WHERE household_id = ? AND role = 'admin' AND is_active = ?",
                (household_id, is_active_value))
            result = cursor.fetchone()
            admin_count = result['count'] if result else 0
            
            # Prevent demotion if only one admin
            if admin_count <= 1:
                return (False, "Cannot demote the only admin. Promote another member first.")
            
            # Demote to member
            self._execute(cursor, 
                "UPDATE users SET role = 'member' WHERE id = ? AND household_id = ?",
                (user_id, household_id))
            
            self.conn.commit()
            return (True, "Admin demoted to member successfully")
        except Exception as e:
            self.conn.rollback()
            print(f"Error demoting admin: {str(e)}")
            return (False, str(e))
    
    def count_household_admins(self, household_id):
        """Count active admins in a household"""
        try:
            cursor = self.conn.cursor()
            is_active_value = True if self.use_postgres else 1
            self._execute(cursor,
                "SELECT COUNT(*) as count FROM users WHERE household_id = ? AND role = 'admin' AND is_active = ?",
                (household_id, is_active_value))
            result = cursor.fetchone()
            return result['count'] if result else 0
        except Exception as e:
            print(f"Error counting admins: {str(e)}")
            return 0
    
    def reset_user_password(self, user_id):
        """Reset user password and generate new invite token (for admins to force password reset)"""
        try:
            cursor = self.conn.cursor()
            
            # Generate new invite token
            new_token = self.generate_invite_token()
            
            # Generate temp password (user must use token to set real password)
            temp_password = secrets.token_urlsafe(16)
            password_hash = self._hash_password(temp_password)
            
            # Update user with new token and temp password (invalidates old password)
            self._execute(cursor, '''
                UPDATE users 
                SET password_hash = ?, invite_token = ?
                WHERE id = ?
            ''', (password_hash, new_token, user_id))
            
            self.conn.commit()
            return (True, new_token, "Password reset successfully")
        except Exception as e:
            self.conn.rollback()
            print(f"Error resetting password: {str(e)}")
            return (False, None, str(e))
    
    def add_member_to_family_super_admin(self, household_id, email, full_name, relationship):
        """Super admin adds a new member to a family"""
        try:
            cursor = self.conn.cursor()
            
            # Check if email already exists
            self._execute(cursor, 'SELECT id FROM users WHERE email = ?', (email,))
            if cursor.fetchone():
                return (False, None, "Email already exists")
            
            # Generate temporary password and invite token
            temp_password = secrets.token_urlsafe(16)
            password_hash = self._hash_password(temp_password)
            invite_token = self.generate_invite_token()
            
            # Create member with appropriate method for database type
            is_active_value = True if self.use_postgres else 1
            if self.use_postgres:
                self._execute(cursor, '''
                    INSERT INTO users (household_id, email, password_hash, full_name, role, relationship, invite_token, is_active)
                    VALUES (?, ?, ?, ?, 'member', ?, ?, ?)
                    RETURNING id
                ''', (household_id, email, password_hash, full_name, relationship, invite_token, is_active_value))
                member_id = cursor.fetchone()['id']
            else:
                self._execute(cursor, '''
                    INSERT INTO users (household_id, email, password_hash, full_name, role, relationship, invite_token, is_active)
                    VALUES (?, ?, ?, ?, 'member', ?, ?, ?)
                ''', (household_id, email, password_hash, full_name, relationship, invite_token, is_active_value))
                member_id = cursor.lastrowid
            
            self.conn.commit()
            return (True, member_id, invite_token)
        except Exception as e:
            print(f"Error adding member to family: {str(e)}")
            import traceback
            traceback.print_exc()
            self.conn.rollback()
            return (False, None, str(e))
    
    
    # ==================== INCOME OPERATIONS (USER-SCOPED) ====================
    
    def add_income(self, user_id, date, source, amount, bank_id=None, bank_name=None):
        """Add a new income entry for a user"""
        try:
            cursor = self.conn.cursor()
            self._execute(cursor,
                'INSERT INTO income (user_id, date, source, amount, bank_id, bank_name) VALUES (?, ?, ?, ?, ?, ?)',
                (user_id, date, source, float(amount), bank_id, bank_name)
            )
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error adding income: {str(e)}")
            import traceback
            traceback.print_exc()
            self.conn.rollback()
            return False
    
    def get_all_income(self, user_id):
        """Get all income entries for a user"""
        try:
            query = 'SELECT date as "Date", source as "Source", amount as "Amount" FROM income WHERE user_id = ? ORDER BY date DESC'
            # Use engine for pandas queries if PostgreSQL
            conn_to_use = self.engine if (self.use_postgres and self.engine) else self.conn
            if self.use_postgres and self.engine:
                # For PostgreSQL, replace ? with parameter placeholder
                query = 'SELECT date as "Date", source as "Source", amount as "Amount" FROM income WHERE user_id = %s ORDER BY date DESC'
            df = pd.read_sql_query(query, conn_to_use, params=(user_id,))
            return df
        except Exception as e:
            print(f"Error fetching income: {str(e)}")
            import traceback
            traceback.print_exc()
            return pd.DataFrame(columns=["Date", "Source", "Amount"])
    
    def get_income_with_ids(self, user_id):
        """Get all income entries with IDs for editing"""
        try:
            query = 'SELECT id, date, source, amount, bank_id, bank_name FROM income WHERE user_id = ? ORDER BY date DESC'
            # Use engine for pandas queries if PostgreSQL
            conn_to_use = self.engine if (self.use_postgres and self.engine) else self.conn
            if self.use_postgres and self.engine:
                # For PostgreSQL, replace ? with parameter placeholder
                query = 'SELECT id, date, source, amount, bank_id, bank_name FROM income WHERE user_id = %s ORDER BY date DESC'
            df = pd.read_sql_query(query, conn_to_use, params=(user_id,))
            return df
        except Exception as e:
            print(f"Error fetching income with IDs: {str(e)}")
            import traceback
            traceback.print_exc()
            return pd.DataFrame(columns=["id", "date", "source", "amount", "bank_id", "bank_name"])

    
    def update_income(self, income_id, user_id, date, source, amount):
        """Update an existing income entry"""
        try:
            cursor = self.conn.cursor()
            self._execute(cursor,
                'UPDATE income SET date = ?, source = ?, amount = ? WHERE id = ? AND user_id = ?',
                (date, source, float(amount), income_id, user_id)
            )
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error updating income: {str(e)}")
            return False
    
    def delete_income(self, income_id, user_id):
        """Delete an income entry"""
        try:
            cursor = self.conn.cursor()
            self._execute(cursor, 'DELETE FROM income WHERE id = ? AND user_id = ?', (income_id, user_id))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error deleting income: {str(e)}")
            return False
    
    def get_total_income(self, user_id, year, month):
        """Get total income amount for a specific user and period"""
        try:
            cursor = self.conn.cursor()
            # Income dates are stored as strings in format YYYY-MM-DD
            # Filter by year and month using LIKE pattern matching
            year_month_pattern = f"{year}-{month:02d}-%"
            self._execute(cursor, '''
                SELECT SUM(amount) as total
                FROM income
                WHERE user_id = ? AND date LIKE ?
            ''', (user_id, year_month_pattern))
            result = cursor.fetchone()
            return float(result['total']) if result and result['total'] else 0.0
        except Exception as e:
            print(f"Error getting total income: {str(e)}")
            return 0.0
    
    # ==================== ALLOCATION OPERATIONS (USER-SCOPED) ====================
    
    def add_allocation(self, user_id, category, allocated_amount, year, month, bank_id=None, bank_name=None):
        """Add a new allocation for a category with period"""
        try:
            cursor = self.conn.cursor()
            balance = allocated_amount
            self._execute(cursor,
                'INSERT INTO allocations (user_id, category, year, month, allocated_amount, spent_amount, balance, bank_id, bank_name) VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?)',
                (user_id, category, year, month, float(allocated_amount), float(balance), bank_id, bank_name)
            )
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error adding allocation: {str(e)}")
            import traceback
            traceback.print_exc()
            self.conn.rollback()
            return False
    
    def get_all_allocations(self, user_id, year=None, month=None):
        """Get all allocations for a user with live spent amounts computed from expenses for each period"""
        try:
            if year and month:
                query = '''
                    SELECT 
                        a.id,
                        a.category as "Category", 
                        a.allocated_amount as "Allocated Amount", 
                        COALESCE(SUM(e.amount), 0) as "Spent Amount", 
                        (a.allocated_amount - COALESCE(SUM(e.amount), 0)) as "Balance",
                        a.bank_id,
                        a.bank_name
                    FROM allocations a
                    LEFT JOIN expenses e
                        ON e.user_id = a.user_id
                        AND e.category = a.category
                        AND CAST(SUBSTR(e.date, 1, 4) AS INTEGER) = a.year
                        AND CAST(SUBSTR(e.date, 6, 2) AS INTEGER) = a.month
                    WHERE a.user_id = ? AND a.year = ? AND a.month = ?
                    GROUP BY a.id, a.category, a.allocated_amount, a.bank_id, a.bank_name
                    ORDER BY a.category
                '''
                params = (user_id, year, month)
            else:
                query = '''
                    SELECT 
                        a.id,
                        a.category as "Category", 
                        a.allocated_amount as "Allocated Amount", 
                        COALESCE(SUM(e.amount), 0) as "Spent Amount", 
                        (a.allocated_amount - COALESCE(SUM(e.amount), 0)) as "Balance",
                        a.bank_id,
                        a.bank_name
                    FROM allocations a
                    LEFT JOIN expenses e
                        ON e.user_id = a.user_id
                        AND e.category = a.category
                        AND CAST(SUBSTR(e.date, 1, 4) AS INTEGER) = a.year
                        AND CAST(SUBSTR(e.date, 6, 2) AS INTEGER) = a.month
                    WHERE a.user_id = ?
                    GROUP BY a.id, a.category, a.allocated_amount, a.bank_id, a.bank_name
                    ORDER BY a.category
                '''
                params = (user_id,)
            
            # Use engine for pandas queries if PostgreSQL
            conn_to_use = self.engine if (self.use_postgres and self.engine) else self.conn
            if self.use_postgres and self.engine:
                query = query.replace('?', '%s')
            df = pd.read_sql_query(query, conn_to_use, params=params)
            return df
        except Exception as e:
            print(f"Error fetching allocations: {str(e)}")
            import traceback
            traceback.print_exc()
            return pd.DataFrame(columns=["Category", "Allocated Amount", "Spent Amount", "Balance"])

    def recalculate_allocation_spent(self, user_id, category, year, month):
        """Recalculate spent_amount and balance for a single (user_id, category, year, month) from expenses"""
        try:
            self._ensure_connection()
            cursor = self.conn.cursor()
            self._execute(
                cursor,
                'SELECT id, allocated_amount FROM allocations WHERE user_id = ? AND category = ? AND year = ? AND month = ?',
                (user_id, category, year, month)
            )
            alloc = cursor.fetchone()
            if not alloc:
                return True
            self._execute(
                cursor,
                '''SELECT COALESCE(SUM(amount), 0) as total_spent
                   FROM expenses
                   WHERE user_id = ? AND category = ?
                     AND CAST(SUBSTR(date, 1, 4) AS INTEGER) = ?
                     AND CAST(SUBSTR(date, 6, 2) AS INTEGER) = ?''',
                (user_id, category, year, month)
            )
            res = cursor.fetchone()
            total_spent = float(res['total_spent'] if isinstance(res, dict) else res[0]) if res else 0.0
            allocated = float(alloc['allocated_amount'] if isinstance(alloc, dict) else alloc[1])
            alloc_id = alloc['id'] if isinstance(alloc, dict) else alloc[0]
            self._execute(
                cursor,
                'UPDATE allocations SET spent_amount = ?, balance = ? WHERE id = ?',
                (total_spent, allocated - total_spent, alloc_id)
            )
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error recalculating allocation spent: {e}")
            self.conn.rollback()
            return False

    def get_category_allocation_balance(self, user_id, category, year, month):
        """Return remaining balance (allocated - live spent) for (user_id, category, year, month), or None if no allocation exists."""
        try:
            self._ensure_connection()
            cursor = self.conn.cursor()
            self._execute(
                cursor,
                'SELECT allocated_amount FROM allocations WHERE user_id = ? AND category = ? AND year = ? AND month = ?',
                (user_id, category, int(year), int(month))
            )
            alloc = cursor.fetchone()
            if not alloc:
                return None
            allocated = float(alloc['allocated_amount'] if isinstance(alloc, dict) else alloc[0])
            self._execute(
                cursor,
                '''SELECT COALESCE(SUM(amount), 0) AS total_spent
                   FROM expenses
                   WHERE user_id = ? AND category = ?
                     AND CAST(SUBSTR(date, 1, 4) AS INTEGER) = ?
                     AND CAST(SUBSTR(date, 6, 2) AS INTEGER) = ?''',
                (user_id, category, int(year), int(month))
            )
            res = cursor.fetchone()
            total_spent = float(res['total_spent'] if isinstance(res, dict) else res[0]) if res else 0.0
            return round(allocated - total_spent, 2)
        except Exception as e:
            print(f"Error getting category allocation balance: {e}")
            try:
                self.conn.rollback()
            except Exception:
                pass
            return None

    def recalculate_all_allocations(self):
        """Recalculate spent_amount and balance for all allocations scoped by (user_id, category, year, month)"""
        self._ensure_connection()
        cursor = self.conn.cursor()
        self._execute(cursor, 'SELECT id, user_id, category, year, month, allocated_amount FROM allocations')
        allocations = cursor.fetchall()
        fixed_count = 0
        for alloc in allocations:
            aid = alloc['id'] if isinstance(alloc, dict) else alloc[0]
            uid = alloc['user_id'] if isinstance(alloc, dict) else alloc[1]
            cat = alloc['category'] if isinstance(alloc, dict) else alloc[2]
            yr = alloc['year'] if isinstance(alloc, dict) else alloc[3]
            mo = alloc['month'] if isinstance(alloc, dict) else alloc[4]
            allocated = float(alloc['allocated_amount'] if isinstance(alloc, dict) else alloc[5])
            self._execute(
                cursor,
                '''SELECT COALESCE(SUM(amount), 0) as total_spent
                   FROM expenses
                   WHERE user_id = ? AND category = ?
                     AND CAST(SUBSTR(date, 1, 4) AS INTEGER) = ?
                     AND CAST(SUBSTR(date, 6, 2) AS INTEGER) = ?''',
                (uid, cat, yr, mo)
            )
            res = cursor.fetchone()
            total_spent = float(res['total_spent'] if isinstance(res, dict) else res[0]) if res else 0.0
            self._execute(
                cursor,
                'UPDATE allocations SET spent_amount = ?, balance = ? WHERE id = ?',
                (total_spent, allocated - total_spent, aid)
            )
            fixed_count += 1
        self.conn.commit()
        return fixed_count
    
    def get_categories(self, user_id, year=None, month=None):
        """Get list of all allocation categories for a user, optionally filtered by period"""
        try:
            cursor = self.conn.cursor()
            if year and month:
                self._execute(cursor, 'SELECT DISTINCT category FROM allocations WHERE user_id = ? AND year = ? AND month = ? ORDER BY category', (user_id, year, month))
            else:
                self._execute(cursor, 'SELECT DISTINCT category FROM allocations WHERE user_id = ? ORDER BY category', (user_id,))
            rows = cursor.fetchall()
            return [row['category'] for row in rows]
        except Exception as e:
            print(f"Error fetching categories: {str(e)}")
            return []
    
    def get_past_allocations(self, user_id, exclude_year, exclude_month):
        """Get distinct allocation categories from past 6 months (excluding current period)"""
        try:
            from datetime import datetime, timedelta
            cursor = self.conn.cursor()
            
            # Calculate date 6 months ago
            current_date = datetime(exclude_year, exclude_month, 1)
            six_months_ago = current_date - timedelta(days=180)
            
            # Get allocations from past 6 months, excluding current period
            self._execute(cursor, '''
                SELECT DISTINCT category, allocated_amount, year, month
                FROM allocations
                WHERE user_id = ?
                  AND NOT (year = ? AND month = ?)
                  AND ((year > ?) OR (year = ? AND month >= ?))
                ORDER BY year DESC, month DESC, category
            ''', (user_id, 
                  exclude_year, exclude_month,
                  six_months_ago.year, six_months_ago.year, six_months_ago.month))
            
            results = cursor.fetchall()
            
            # Get unique categories (most recent occurrence)
            seen_categories = set()
            unique_allocations = []
            for row in results:
                if row['category'] not in seen_categories:
                    unique_allocations.append({
                        'category': row['category'],
                        'amount': float(row['allocated_amount'])
                    })
                    seen_categories.add(row['category'])
            
            return unique_allocations
        except Exception as e:
            print(f"Error getting past allocations: {str(e)}")
            import traceback
            traceback.print_exc()
            return []
    
    def get_allocations_with_ids(self, user_id, year=None, month=None):
        """Get all allocations with IDs for editing, optionally filtered by period"""
        try:
            if year and month:
                query = 'SELECT id, category, year, month, allocated_amount, spent_amount, balance FROM allocations WHERE user_id = ? AND year = ? AND month = ? ORDER BY category'
                params = (user_id, year, month)
            else:
                query = 'SELECT id, category, year, month, allocated_amount, spent_amount, balance FROM allocations WHERE user_id = ? ORDER BY category'
                params = (user_id,)
            
            # Use engine for pandas queries if PostgreSQL
            conn_to_use = self.engine if (self.use_postgres and self.engine) else self.conn
            if self.use_postgres and self.engine:
                query = query.replace('?', '%s')
            df = pd.read_sql_query(query, conn_to_use, params=params)
            return df
        except Exception as e:
            print(f"Error fetching allocations with IDs: {str(e)}")
            import traceback
            traceback.print_exc()
            return pd.DataFrame(columns=["id", "category", "year", "month", "allocated_amount", "spent_amount", "balance"])

    
    def update_allocation(self, allocation_id, user_id, category, allocated_amount, year, month, bank_id=None, bank_name=None):
        """Update an allocation entry by ID with period and optional bank."""
        try:
            cursor = self.conn.cursor()
            
            # Get current spent amount
            self._execute(cursor,
                'SELECT spent_amount FROM allocations WHERE id = ? AND user_id = ?',
                (allocation_id, user_id)
            )
            result = cursor.fetchone()
            if not result:
                return False
                
            spent_amount = float(result['spent_amount'])
            new_balance = float(allocated_amount) - spent_amount
            
            # Update the allocation with year/month and bank
            self._execute(cursor,
                'UPDATE allocations SET category = ?, year = ?, month = ?, allocated_amount = ?, balance = ?, bank_id = ?, bank_name = ? WHERE id = ? AND user_id = ?',
                (category, year, month, float(allocated_amount), new_balance, bank_id, bank_name, allocation_id, user_id)
            )
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error updating allocation: {str(e)}")
            import traceback
            traceback.print_exc()
            self.conn.rollback()
            return False
    
    def update_allocation_spent(self, user_id, category, expense_amount, year, month):
        """Update spent amount and balance for a category when expense is added (for specific year/month)"""
        try:
            cursor = self.conn.cursor()
            
            self._execute(cursor,
                'SELECT allocated_amount, spent_amount FROM allocations WHERE user_id = ? AND category = ? AND year = ? AND month = ?',
                (user_id, category, year, month)
            )
            row = cursor.fetchone()
            
            if not row:
                print(f"Category '{category}' not found for period {year}-{month}")
                return False
            
            allocated = float(row['allocated_amount'])
            current_spent = float(row['spent_amount'])
            
            new_spent = current_spent + float(expense_amount)
            new_balance = allocated - new_spent
            
            self._execute(cursor,
                'UPDATE allocations SET spent_amount = ?, balance = ? WHERE user_id = ? AND category = ? AND year = ? AND month = ?',
                (new_spent, new_balance, user_id, category, year, month)
            )
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error updating allocation: {str(e)}")
            import traceback
            traceback.print_exc()
            return False
    
    def update_allocation_amount(self, user_id, category, new_allocated_amount):
        """Update allocated amount for a category"""
        try:
            cursor = self.conn.cursor()
            
            cursor.execute(
                'SELECT spent_amount FROM allocations WHERE user_id = ? AND category = ?',
                (user_id, category)
            )
            row = cursor.fetchone()
            
            if not row:
                print(f"Category '{category}' not found")
                return False
            
            current_spent = float(row['spent_amount'])
            new_balance = float(new_allocated_amount) - current_spent
            
            cursor.execute(
                'UPDATE allocations SET allocated_amount = ?, balance = ?, updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND category = ?',
                (float(new_allocated_amount), new_balance, user_id, category)
            )
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error updating allocation amount: {str(e)}")
            return False
    
    def delete_allocation(self, user_id, category):
        """Delete an allocation category"""
        try:
            cursor = self.conn.cursor()
            cursor.execute('DELETE FROM allocations WHERE user_id = ? AND category = ?', (user_id, category))
            self.conn.commit()
            return cursor.rowcount > 0
        except Exception as e:
            print(f"Error deleting allocation: {str(e)}")
            return False
    
    def delete_allocation_by_id(self, allocation_id, user_id):
        """Delete an allocation by ID"""
        try:
            cursor = self.conn.cursor()
            self._execute(cursor, 'DELETE FROM allocations WHERE id = ? AND user_id = ?', (allocation_id, user_id))
            self.conn.commit()
            return cursor.rowcount > 0
        except Exception as e:
            print(f"Error deleting allocation: {str(e)}")
            return False
    
    # ==================== EXPENSE OPERATIONS (USER-SCOPED) ====================
    
    def add_expense(self, user_id, date, category, amount, comment, subcategory=None, payment_mode=None, payment_details=None):
        """Add a new expense and auto-update allocation"""
        try:
            cursor = self.conn.cursor()
            
            self._execute(cursor,
                'INSERT INTO expenses (user_id, date, category, amount, comment, subcategory, payment_mode, payment_details) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                (user_id, date, category, float(amount), comment, subcategory, payment_mode, payment_details)
            )
            
            # Extract year and month from date string (format: YYYY-MM-DD)
            try:
                year, month = int(date[:4]), int(date[5:7])
                self.update_allocation_spent(user_id, category, amount, year, month)
            except (ValueError, IndexError) as e:
                print(f"Warning: Could not extract year/month from date '{date}': {e}")
            
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error adding expense: {str(e)}")
            self.conn.rollback()
            return False
    
    def get_all_expenses(self, user_id):
        """Get all expenses for a user"""
        try:
            query = '''
                SELECT 
                    id,
                    date as "Date", 
                    category as "Category",
                    subcategory as "Subcategory",
                    amount as "Amount", 
                    comment as "Comment",
                    payment_mode as "Payment_Mode",
                    payment_details as "Payment_Details",
                    spend_type as "Spend_Type"
                FROM expenses 
                WHERE user_id = ?
                ORDER BY date DESC
            '''
            # Use engine for pandas queries if PostgreSQL
            conn_to_use = self.engine if (self.use_postgres and self.engine) else self.conn
            if self.use_postgres and self.engine:
                query = query.replace('?', '%s')
            df = pd.read_sql_query(query, conn_to_use, params=(user_id,))
            return df
        except Exception as e:
            print(f"Error fetching expenses: {str(e)}")
            import traceback
            traceback.print_exc()
            return pd.DataFrame(columns=["id", "Date", "Category", "Subcategory", "Amount", "Comment", "Payment_Mode", "Payment_Details", "Spend_Type"])
    
    def get_total_expenses(self, user_id):
        """Calculate total expenses for a user"""
        try:
            cursor = self.conn.cursor()
            self._execute(cursor, 'SELECT SUM(amount) as total FROM expenses WHERE user_id = ?', (user_id,))
            result = cursor.fetchone()
            return result['total'] if result['total'] else 0
        except Exception as e:
            print(f"Error calculating total expenses: {str(e)}")
            return 0
    
    def get_expenses_by_category(self, user_id, category):
        """Get expenses filtered by category"""
        try:
            query = '''
                SELECT 
                    date as "Date", 
                    category as "Category", 
                    amount as "Amount", 
                    comment as "Comment" 
                FROM expenses 
                WHERE user_id = ? AND category = ?
                ORDER BY date DESC
            '''
            df = pd.read_sql_query(query, self.conn, params=(user_id, category))
            return df
        except Exception as e:
            print(f"Error fetching expenses by category: {str(e)}")
            return pd.DataFrame(columns=["Date", "Category", "Amount", "Comment"])
    
    def get_expenses_with_ids(self, user_id):
        """Get all expenses with IDs for editing"""
        try:
            query = 'SELECT id, date, category, amount, subcategory, comment, payment_mode, payment_details, spend_type FROM expenses WHERE user_id = ? ORDER BY date DESC'
            # Use engine for pandas queries if PostgreSQL
            conn_to_use = self.engine if (self.use_postgres and self.engine) else self.conn
            if self.use_postgres and self.engine:
                # For PostgreSQL, replace ? with parameter placeholder
                query = 'SELECT id, date, category, amount, subcategory, comment, payment_mode, payment_details, spend_type FROM expenses WHERE user_id = %s ORDER BY date DESC'
            df = pd.read_sql_query(query, conn_to_use, params=(user_id,))
            return df
        except Exception as e:
            print(f"Error fetching expenses with IDs: {str(e)}")
            import traceback
            traceback.print_exc()
            return pd.DataFrame(columns=["id", "date", "category", "amount", "subcategory", "comment", "payment_mode", "payment_details", "spend_type"])

    
    def update_expense(self, expense_id, user_id, date, category, amount, old_category, old_amount, comment, subcategory=None, old_date=None, payment_mode=None, payment_details=None, spend_type=None):
        """Update an existing expense and adjust allocations"""
        try:
            cursor = self.conn.cursor()
            
            # Extract year/month from old and new dates
            try:
                if old_date:
                    old_year, old_month = int(old_date[:4]), int(old_date[5:7])
                else:
                    # If old_date not provided, use the date from the expense
                    self._execute(cursor, 'SELECT date FROM expenses WHERE id = ? AND user_id = ?', (expense_id, user_id))
                    old_expense = cursor.fetchone()
                    if old_expense:
                        old_date_str = old_expense['date']
                        old_year, old_month = int(old_date_str[:4]), int(old_date_str[5:7])
                    else:
                        print(f"Warning: Could not find old expense {expense_id}")
                        old_year, old_month = None, None
                
                new_year, new_month = int(date[:4]), int(date[5:7])
            except (ValueError, IndexError) as e:
                print(f"Warning: Could not extract year/month from dates: {e}")
                old_year, old_month, new_year, new_month = None, None, None, None
            
            # Revert old allocation if we have old date info
            if old_year and old_month:
                self._execute(cursor,
                    'SELECT allocated_amount, spent_amount FROM allocations WHERE user_id = ? AND category = ? AND year = ? AND month = ?',
                    (user_id, old_category, old_year, old_month)
                )
                old_row = cursor.fetchone()
                if old_row:
                    old_allocated = float(old_row['allocated_amount'])
                    old_spent = float(old_row['spent_amount'])
                    new_old_spent = old_spent - float(old_amount)
                    new_old_balance = old_allocated - new_old_spent
                    self._execute(cursor,
                        'UPDATE allocations SET spent_amount = ?, balance = ? WHERE user_id = ? AND category = ? AND year = ? AND month = ?',
                        (new_old_spent, new_old_balance, user_id, old_category, old_year, old_month)
                    )
            
            # Update new allocation if we have new date info
            if new_year and new_month:
                self._execute(cursor,
                    'SELECT allocated_amount, spent_amount FROM allocations WHERE user_id = ? AND category = ? AND year = ? AND month = ?',
                    (user_id, category, new_year, new_month)
                )
                new_row = cursor.fetchone()
                if new_row:
                    new_allocated = float(new_row['allocated_amount'])
                    new_spent = float(new_row['spent_amount'])
                    new_new_spent = new_spent + float(amount)
                    new_new_balance = new_allocated - new_new_spent
                    self._execute(cursor,
                        'UPDATE allocations SET spent_amount = ?, balance = ? WHERE user_id = ? AND category = ? AND year = ? AND month = ?',
                        (new_new_spent, new_new_balance, user_id, category, new_year, new_month)
                    )
            
            self.conn.commit()
            if subcategory and str(subcategory).strip():
                self.ensure_global_subcategory(str(subcategory).strip(), user_id)
            if payment_details and str(payment_details).strip():
                self.ensure_user_payment_detail(user_id, str(payment_details).strip())
            return True
        except Exception as e:
            print(f"Error updating expense: {str(e)}")
            import traceback
            traceback.print_exc()
            self.conn.rollback()
            return False
    
    def delete_expense(self, expense_id, user_id, category, amount):
        """Delete an expense and update allocation"""
        try:
            cursor = self.conn.cursor()
            
            # First get the expense date to know which allocation to update
            self._execute(cursor, 'SELECT date FROM expenses WHERE id = ? AND user_id = ?', (expense_id, user_id))
            expense = cursor.fetchone()
            
            if not expense:
                print(f"Expense {expense_id} not found")
                return False
            
            # Extract year/month from expense date
            try:
                expense_date = expense['date']
                year, month = int(expense_date[:4]), int(expense_date[5:7])
                
                self._execute(cursor,
                    'SELECT allocated_amount, spent_amount FROM allocations WHERE user_id = ? AND category = ? AND year = ? AND month = ?',
                    (user_id, category, year, month)
                )
                row = cursor.fetchone()
                if row:
                    allocated = float(row['allocated_amount'])
                    spent = float(row['spent_amount'])
                    new_spent = spent - float(amount)
                    new_balance = allocated - new_spent
                    self._execute(cursor,
                        'UPDATE allocations SET spent_amount = ?, balance = ?, updated_at = CURRENT_TIMESTAMP WHERE user_id = ? AND category = ? AND year = ? AND month = ?',
                        (new_spent, new_balance, user_id, category, year, month)
                    )
            except (ValueError, IndexError) as e:
                print(f"Warning: Could not extract year/month from expense date: {e}")
            
            self._execute(cursor, 'DELETE FROM expenses WHERE id = ? AND user_id = ?', (expense_id, user_id))
            
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error deleting expense: {str(e)}")
            self.conn.rollback()
            return False
    
    # ==================== ADMIN ANALYTICS (HOUSEHOLD-WIDE) ====================
    
    def get_household_total_income(self, household_id):
        """Get total income for entire household"""
        try:
            cursor = self.conn.cursor()
            self._execute(cursor, '''
                SELECT SUM(i.amount) as total
                FROM income i
                JOIN users u ON i.user_id = u.id
                WHERE u.household_id = ?
            ''', (household_id,))
            result = cursor.fetchone()
            return result['total'] if result['total'] else 0
        except Exception as e:
            print(f"Error calculating household income: {str(e)}")
            return 0
    
    def get_household_total_expenses(self, household_id):
        """Get total expenses for entire household"""
        try:
            cursor = self.conn.cursor()
            self._execute(cursor, '''
                SELECT SUM(e.amount) as total
                FROM expenses e
                JOIN users u ON e.user_id = u.id
                WHERE u.household_id = ?
            ''', (household_id,))
            result = cursor.fetchone()
            return result['total'] if result['total'] else 0
        except Exception as e:
            print(f"Error calculating household expenses: {str(e)}")
            return 0
    
    def get_household_member_summary(self, household_id):
        """Get member-wise financial summary"""
        try:
            # Use appropriate parameter placeholder
            param_placeholder = '%s' if self.use_postgres else '?'
            query = f'''
                SELECT 
                    u.full_name as Member,
                    COALESCE(SUM(i.amount), 0) as Income,
                    COALESCE(SUM(e.amount), 0) as Expenses,
                    COALESCE(SUM(i.amount), 0) - COALESCE(SUM(e.amount), 0) as Savings
                FROM users u
                LEFT JOIN income i ON u.id = i.user_id
                LEFT JOIN expenses e ON u.id = e.user_id
                WHERE u.household_id = {param_placeholder}
                GROUP BY u.id, u.full_name
                ORDER BY u.full_name
            '''
            # Use engine for pandas queries if PostgreSQL
            conn_to_use = self.engine if (self.use_postgres and self.engine) else self.conn
            df = pd.read_sql_query(query, conn_to_use, params=(household_id,))
            print(f"DEBUG: get_household_member_summary returned {len(df)} rows for household {household_id}")
            return df
        except Exception as e:
            print(f"Error getting member summary: {str(e)}")
            import traceback
            traceback.print_exc()
            return pd.DataFrame()
    
    
    def execute_chatbot_query(self, sql_query: str, user_id: int, family_id: int, role: str):
        """
        Execute a safe, read-only query for the chatbot
        
        Args:
            sql_query: SQL query to execute (must be SELECT only)
            user_id: Current user's ID
            family_id: User's household ID
            role: User's role ('member', 'admin', 'superadmin')
        
        Returns:
            List of result rows or error message
        """
        try:
            # Security validations
            sql_upper = sql_query.upper().strip()
            
            # Must be SELECT only
            if not sql_upper.startswith("SELECT"):
                return {"error": "Only SELECT queries are allowed"}
            
            # Block dangerous keywords
            dangerous_keywords = ["DROP", "DELETE", "UPDATE", "INSERT", "ALTER", "CREATE", "TRUNCATE", "EXECUTE", "--"]
            if any(keyword in sql_upper for keyword in dangerous_keywords):
                return {"error": "Query contains forbidden operations"}
            
            # Execute query
            self._ensure_connection()
            cursor = self.conn.cursor()
            cursor.execute(sql_query)
            
            # Fetch results
            results = cursor.fetchall()
            
            # Convert to list of dicts
            if self.use_postgres:
                # RealDictCursor already returns dicts
                return [dict(row) for row in results]
            else:
                # SQLite Row factory
                return [dict(row) for row in results]
                
        except Exception as e:
            print(f"❌ Chatbot query error: {e}")
            return {"error": f"Query execution failed: {str(e)}"}
    
    # ==================== SAVINGS MANAGEMENT ====================
    
    def add_saving(self, user_id, date, category, amount, notes):
        """Add a new saving entry"""
        try:
            cursor = self.conn.cursor()
            self._execute(cursor, '''
                INSERT INTO savings (user_id, date, category, amount, notes)
                VALUES (?, ?, ?, ?, ?)
            ''', (user_id, date, category, amount, notes))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error adding saving: {str(e)}")
            self.conn.rollback()
            return False
    
    def get_all_savings(self, user_id, year=None, month=None):
        """Get all savings for a user, optionally filtered by period"""
        try:
            param_placeholder = '%s' if self.use_postgres else '?'
            
            if year and month:
                # Filter by specific month
                query = f'''
                    SELECT date, category, amount, notes
                    FROM savings
                    WHERE user_id = {param_placeholder}
                    AND strftime('%Y', date) = {param_placeholder}
                    AND strftime('%m', date) = {param_placeholder}
                    ORDER BY date DESC
                '''
                params = (user_id, str(year), f'{month:02d}')
            else:
                # Get all savings
                query = f'''
                    SELECT date, category, amount, notes
                    FROM savings
                    WHERE user_id = {param_placeholder}
                    ORDER BY date DESC
                '''
                params = (user_id,)
            
            conn_to_use = self.engine if (self.use_postgres and self.engine) else self.conn
            df = pd.read_sql_query(query, conn_to_use, params=params)
            
            # Format columns for display
            if not df.empty:
                df['Date'] = df['date']
                df['Category'] = df['category']
                df['Amount'] = df['amount'].apply(lambda x: float(x))
                df['Notes'] = df['notes'].fillna('')
                df = df[['Date', 'Category', 'Amount', 'Notes']]
            
            return df
        except Exception as e:
            print(f"Error fetching savings: {str(e)}")
            import traceback
            traceback.print_exc()
            return pd.DataFrame()
    
    def get_savings_with_ids(self, user_id, year=None, month=None):
        """Get savings with IDs for editing"""
        try:
            param_placeholder = '%s' if self.use_postgres else '?'
            
            if year and month:
                query = f'''
                    SELECT id, date, category, amount, notes
                    FROM savings
                    WHERE user_id = {param_placeholder}
                    AND strftime('%Y', date) = {param_placeholder}
                    AND strftime('%m', date) = {param_placeholder}
                    ORDER BY date DESC
                '''
                params = (user_id, str(year), f'{month:02d}')
            else:
                query = f'''
                    SELECT id, date, category, amount, notes
                    FROM savings
                    WHERE user_id = {param_placeholder}
                    ORDER BY date DESC
                '''
                params = (user_id,)
            
            conn_to_use = self.engine if (self.use_postgres and self.engine) else self.conn
            df = pd.read_sql_query(query, conn_to_use, params=params)
            return df
        except Exception as e:
            print(f"Error fetching savings with IDs: {str(e)}")
            return pd.DataFrame()
    
    def update_saving(self, saving_id, date, category, amount, notes):
        """Update an existing saving entry"""
        try:
            cursor = self.conn.cursor()
            self._execute(cursor, '''
                UPDATE savings
                SET date = ?, category = ?, amount = ?, notes = ?
                WHERE id = ?
            ''', (date, category, amount, notes, saving_id))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error updating saving: {str(e)}")
            self.conn.rollback()
            return False
    
    def delete_saving(self, saving_id):
        """Delete a saving entry"""
        try:
            cursor = self.conn.cursor()
            self._execute(cursor, 'DELETE FROM savings WHERE id = ?', (saving_id,))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error deleting saving: {str(e)}")
            self.conn.rollback()
            return False
    
    def get_total_savings(self, user_id, year=None, month=None):
        """Get total savings amount for a user, optionally filtered by period"""
        try:
            cursor = self.conn.cursor()
            param_placeholder = '%s' if self.use_postgres else '?'
            
            if year and month:
                query = f'''
                    SELECT SUM(amount) as total
                    FROM savings
                    WHERE user_id = {param_placeholder}
                    AND strftime('%Y', date) = {param_placeholder}
                    AND strftime('%m', date) = {param_placeholder}
                '''
                self._execute(cursor, query, (user_id, str(year), f'{month:02d}'))
            else:
                query = f'''
                    SELECT SUM(amount) as total
                    FROM savings
                    WHERE user_id = {param_placeholder}
                '''
                self._execute(cursor, query, (user_id,))
            
            result = cursor.fetchone()
            return float(result['total']) if result and result['total'] else 0.0
        except Exception as e:
            print(f"Error calculating total savings: {str(e)}")
            return 0.0
    
    # ==================== INCOME MANAGEMENT (Mobile API Support) ====================
    
    def add_income(self, user_id, date, source, amount, bank_id=None, bank_name=None):
        """Add a new income entry"""
        try:
            cursor = self.conn.cursor()
            self._execute(cursor, '''
                INSERT INTO income (user_id, date, source, amount, bank_id, bank_name)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (user_id, date, source, amount, bank_id, bank_name))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error adding income: {str(e)}")
            self.conn.rollback()
            return False
    
    
    # ==================== EXPENSE MANAGEMENT (Mobile API Support) ====================
    
    def add_expense(self, user_id, date, category, amount, comment=None, subcategory=None, payment_mode=None, payment_details=None, spend_type=None):
        """Add a new expense entry and sync allocation spent amount"""
        try:
            self._ensure_connection()
            parsed = datetime.strptime(str(date), "%Y-%m-%d")
            year, month = parsed.year, parsed.month
            cursor = self.conn.cursor()
            self._execute(cursor, '''
                INSERT INTO expenses (user_id, date, category, subcategory, amount, comment, year, month, payment_mode, payment_details, spend_type)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (user_id, date, category, subcategory, float(amount), comment, year, month, payment_mode, payment_details, spend_type))
            self.conn.commit()
            if subcategory and str(subcategory).strip():
                self.ensure_global_subcategory(str(subcategory).strip(), user_id)
            if payment_details and str(payment_details).strip():
                self.ensure_user_payment_detail(user_id, str(payment_details).strip())
            self.recalculate_allocation_spent(user_id, category, year, month)
            return True
        except Exception as e:
            print(f"Error adding expense: {str(e)}")
            self.conn.rollback()
            return False
    
    def delete_expense(self, expense_id, user_id=None, category=None, amount=None):
        """Delete an expense entry (supports both old and new signatures)"""
        try:
            cursor = self.conn.cursor()
            self._execute(cursor, 'DELETE FROM expenses WHERE id = ?', (expense_id,))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error deleting expense: {str(e)}")
            self.conn.rollback()
            return False
    
    def close(self):
        """Close database connection"""
        if self.conn:
            self.conn.close()

    def get_available_allocation_periods(self, user_id):
        """Get all periods where allocations exist for a user"""
        try:
            cursor = self.conn.cursor()
            self._execute(cursor, '''
                SELECT DISTINCT year, month 
                FROM allocations 
                WHERE user_id = ?
                ORDER BY year DESC, month DESC
            ''', (user_id,))
            
            periods = cursor.fetchall()
            return [{'year': p['year'] if isinstance(p, dict) else p[0], 
                    'month': p['month'] if isinstance(p, dict) else p[1]} 
                   for p in periods]
        except Exception as e:
            print(f"Error getting allocation periods: {str(e)}")
            return []
    
    def copy_allocations_from_period(self, user_id, from_year, from_month, to_year, to_month):
        """Copy allocations from one period to another"""
        try:
            cursor = self.conn.cursor()
            
            # First check if target period already has allocations
            self._execute(cursor, '''
                SELECT COUNT(*) as count FROM allocations 
                WHERE user_id = ? AND year = ? AND month = ?
            ''', (user_id, to_year, to_month))
            result = cursor.fetchone()
            existing_count = result['count'] if isinstance(result, dict) else result[0]
            
            if existing_count > 0:
                return (False, f"Target period {to_year}-{to_month} already has {existing_count} allocations")
            
            # Get source allocations
            self._execute(cursor, '''
                SELECT category, allocated_amount 
                FROM allocations 
                WHERE user_id = ? AND year = ? AND month = ?
            ''', (user_id, from_year, from_month))
            
            source_allocations = cursor.fetchall()
            
            if not source_allocations:
                return (False, f"No allocations found for {from_year}-{from_month}")
            
            # Copy to target period
            for allocation in source_allocations:
                category = allocation['category'] if isinstance(allocation, dict) else allocation[0]
                amount = allocation['allocated_amount'] if isinstance(allocation, dict) else allocation[1]
                
                self._execute(cursor, '''
                    INSERT INTO allocations (user_id, category, allocated_amount, spent_amount, balance, year, month)
                    VALUES (?, ?, ?, 0, ?, ?, ?)
                ''', (user_id, category, amount, amount, to_year, to_month))
            
            self.conn.commit()
            return (True, f"Copied {len(source_allocations)} allocations from {from_year}-{from_month} to {to_year}-{to_month}")
        except Exception as e:
            print(f"Error copying allocations: {str(e)}")
            self.conn.rollback()
            return (False, str(e))


    def get_savings_years(self, user_id, is_admin, household_id):
        """Get all years where income/allocation data exists for savings view"""
        try:
            cursor = self.conn.cursor()
            
            # Use database-specific date extraction
            if self.use_postgres:
                # PostgreSQL syntax
                if is_admin:
                    self._execute(cursor, '''
                        SELECT DISTINCT EXTRACT(YEAR FROM i.date::date)::integer as year
                        FROM income i JOIN users u ON i.user_id = u.id
                        WHERE u.household_id = %s ORDER BY year DESC
                    ''', (household_id,))
                else:
                    self._execute(cursor, '''
                        SELECT DISTINCT EXTRACT(YEAR FROM date::date)::integer as year
                        FROM income WHERE user_id = %s ORDER BY year DESC
                    ''', (user_id,))
            else:
                # SQLite syntax
                if is_admin:
                    self._execute(cursor, '''
                        SELECT DISTINCT CAST(strftime('%Y', i.date) as INTEGER) as year
                        FROM income i JOIN users u ON i.user_id = u.id
                        WHERE u.household_id = ? ORDER BY year DESC
                    ''', (household_id,))
                else:
                    self._execute(cursor, '''
                        SELECT DISTINCT CAST(strftime('%Y', date) as INTEGER) as year
                        FROM income WHERE user_id = ? ORDER BY year DESC
                    ''', (user_id,))
            
            years = [int(row['year']) if isinstance(row, dict) else int(row[0]) for row in cursor.fetchall()]
            return years
        except Exception as e:
            print(f"Error getting savings years: {str(e)}")
            import traceback
            traceback.print_exc()
            return []
    
    def get_monthly_liquidity_by_member(self, household_id, year, is_admin, user_id=None):
        """Get monthly liquidity (Income - Allocations) grouped by member"""
        try:
            cursor = self.conn.cursor()
            
            if is_admin:
                # For admin - get all household members' liquidity
                self._execute(cursor, '''
                    SELECT 
                        EXTRACT(MONTH FROM i.date::date)::integer as month,
                        u.full_name as member,
                        COALESCE(SUM(i.amount::numeric), 0) as total_income,
                        COALESCE((
                            SELECT SUM(a.allocated_amount::numeric)
                            FROM allocations a 
                            WHERE a.user_id = u.id
                              AND a.year = %s
                              AND a.month = EXTRACT(MONTH FROM i.date::date)::integer
                        ), 0) as total_allocated
                    FROM income i 
                    JOIN users u ON i.user_id = u.id
                    WHERE u.household_id = %s 
                      AND EXTRACT(YEAR FROM i.date::date)::integer = %s
                    GROUP BY EXTRACT(MONTH FROM i.date::date)::integer, u.full_name, u.id
                    ORDER BY month, u.full_name
                ''', (year, household_id, year))
            else:
                # For member - get just their liquidity
                self._execute(cursor, '''
                    SELECT 
                        EXTRACT(MONTH FROM i.date::date)::integer as month,
                        COALESCE(SUM(i.amount::numeric), 0) as total_income,
                        COALESCE((
                            SELECT SUM(a.allocated_amount::numeric)
                            FROM allocations a 
                            WHERE a.user_id = %s
                              AND a.year = %s
                              AND a.month = EXTRACT(MONTH FROM i.date::date)::integer
                        ), 0) as total_allocated
                    FROM income i
                    WHERE i.user_id = %s 
                      AND EXTRACT(YEAR FROM i.date::date)::integer = %s
                    GROUP BY EXTRACT(MONTH FROM i.date::date)::integer
                    ORDER BY month
                ''', (user_id, year, user_id, year))
            
            results = cursor.fetchall()
            data = []
            for row in results:
                if is_admin:
                    month = row['month'] if isinstance(row, dict) else row[0]
                    member = row['member'] if isinstance(row, dict) else row[1]
                    total_income = row['total_income'] if isinstance(row, dict) else row[2]
                    total_allocated = row['total_allocated'] if isinstance(row, dict) else row[3]
                    liquidity = total_income - total_allocated
                    data.append({'month': month, 'member': member, 'liquidity': liquidity})
                else:
                    month = row['month'] if isinstance(row, dict) else row[0]
                    total_income = row['total_income'] if isinstance(row, dict) else row[1]
                    total_allocated = row['total_allocated'] if isinstance(row, dict) else row[2]
                    liquidity = total_income - total_allocated
                    data.append({'month': month, 'liquidity': liquidity})
            
            return pd.DataFrame(data)
        except Exception as e:
            print(f"Error getting monthly liquidity: {str(e)}")
            return pd.DataFrame()
    def get_monthly_liquidity_by_member(self, household_id, year, is_admin, user_id=None):
        """Get monthly liquidity (Income - Allocations) grouped by member"""
        try:
            cursor = self.conn.cursor()
            
            if is_admin:
                self._execute(cursor, '''
                    SELECT 
                        CAST(strftime('%m', i.date) as INTEGER) as month,
                        u.full_name as member,
                        COALESCE(SUM(CAST(i.amount as REAL)), 0) as total_income,
                        COALESCE((SELECT SUM(CAST(a.allocated_amount as REAL))
                             FROM allocations a WHERE a.user_id = u.id
                             AND a.year = ? AND a.month = CAST(strftime('%m', i.date) as INTEGER)), 0) as total_allocated
                    FROM income i JOIN users u ON i.user_id = u.id
                    WHERE u.household_id = ? AND CAST(strftime('%Y', i.date) as INTEGER) = ?
                    GROUP BY CAST(strftime('%m', i.date) as INTEGER), u.full_name, u.id
                    ORDER BY month, u.full_name
                ''', (year, household_id, year))
            else:
                self._execute(cursor, '''
                    SELECT 
                        CAST(strftime('%m', i.date) as INTEGER) as month,
                        COALESCE(SUM(CAST(i.amount as REAL)), 0) as total_income,
                        COALESCE((SELECT SUM(CAST(a.allocated_amount as REAL))
                             FROM allocations a WHERE a.user_id = ?
                             AND a.year = ? AND a.month = CAST(strftime('%m', i.date) as INTEGER)), 0) as total_allocated
                    FROM income i
                    WHERE user_id = ? AND CAST(strftime('%Y', i.date) as INTEGER) = ?
                    GROUP BY CAST(strftime('%m', i.date) as INTEGER)
                    ORDER BY month
                ''', (user_id, year, user_id, year))
            
            results = cursor.fetchall()
            data = []
            for row in results:
                if is_admin:
                    month = row['month'] if isinstance(row, dict) else row[0]
                    member = row['member'] if isinstance(row, dict) else row[1]
                    total_income = row['total_income'] if isinstance(row, dict) else row[2]
                    total_allocated = row['total_allocated'] if isinstance(row, dict) else row[3]
                    liquidity = total_income - total_allocated
                    data.append({'month': month, 'member': member, 'liquidity': liquidity})
                else:
                    month = row['month'] if isinstance(row, dict) else row[0]
                    total_income = row['total_income'] if isinstance(row, dict) else row[1]
                    total_allocated = row['total_allocated'] if isinstance(row, dict) else row[2]
                    liquidity = total_income - total_allocated
                    data.append({'month': month, 'liquidity': liquidity})
            
            return pd.DataFrame(data)
        except Exception as e:
            print(f"Error getting monthly liquidity: {str(e)}")
            return pd.DataFrame()
    def get_monthly_liquidity_by_member_simple(self, household_id, year, is_admin, user_id=None):
        """Get monthly liquidity - simplified version that works reliably"""
        try:
            cursor = self.conn.cursor()
            
            # Get income data with database-specific syntax
            if self.use_postgres:
                # PostgreSQL syntax
                if is_admin:
                    self._execute(cursor, '''
                        SELECT u.full_name as member, u.id as user_id,
                               EXTRACT(MONTH FROM i.date::date)::integer as month,
                               SUM(i.amount::numeric) as total_income
                        FROM income i
                        JOIN users u ON i.user_id = u.id
                        WHERE u.household_id = %s
                          AND EXTRACT(YEAR FROM i.date::date)::integer = %s
                        GROUP BY u.full_name, u.id, EXTRACT(MONTH FROM i.date::date)::integer
                    ''', (household_id, year))
                else:
                    self._execute(cursor, '''
                        SELECT EXTRACT(MONTH FROM date::date)::integer as month,
                               SUM(amount::numeric) as total_income
                        FROM income
                        WHERE user_id = %s
                          AND EXTRACT(YEAR FROM date::date)::integer = %s
                        GROUP BY EXTRACT(MONTH FROM date::date)::integer
                    ''', (user_id, year))
            else:
                # SQLite syntax
                if is_admin:
                    self._execute(cursor, '''
                        SELECT u.full_name as member, u.id as user_id,
                               CAST(strftime('%m', i.date) as INTEGER) as month,
                               SUM(CAST(i.amount as REAL)) as total_income
                        FROM income i
                        JOIN users u ON i.user_id = u.id
                        WHERE u.household_id = ?
                          AND CAST(strftime('%Y', i.date) as INTEGER) = ?
                        GROUP BY u.full_name, u.id, CAST(strftime('%m', i.date) as INTEGER)
                    ''', (household_id, year))
                else:
                    self._execute(cursor, '''
                        SELECT CAST(strftime('%m', date) as INTEGER) as month,
                               SUM(CAST(amount as REAL)) as total_income
                        FROM income
                        WHERE user_id = ?
                          AND CAST(strftime('%Y', date) as INTEGER) = ?
                        GROUP BY CAST(strftime('%m', date) as INTEGER)
                    ''', (user_id, year))
            
            income_rows = cursor.fetchall()
            
            # Get allocation data with database-specific syntax
            if self.use_postgres:
                # PostgreSQL syntax
                if is_admin:
                    self._execute(cursor, '''
                        SELECT u.full_name as member, u.id as user_id, a.month,
                               SUM(a.allocated_amount::numeric) as total_allocated
                        FROM allocations a
                        JOIN users u ON a.user_id = u.id
                        WHERE u.household_id = %s AND a.year = %s
                        GROUP BY u.full_name, u.id, a.month
                    ''', (household_id, year))
                else:
                    self._execute(cursor, '''
                        SELECT month, SUM(allocated_amount::numeric) as total_allocated
                        FROM allocations
                        WHERE user_id = %s AND year = %s
                        GROUP BY month
                    ''', (user_id, year))
            else:
                # SQLite syntax
                if is_admin:
                    self._execute(cursor, '''
                        SELECT u.full_name as member, u.id as user_id, a.month,
                               SUM(CAST(a.allocated_amount as REAL)) as total_allocated
                        FROM allocations a
                        JOIN users u ON a.user_id = u.id
                        WHERE u.household_id = ? AND a.year = ?
                        GROUP BY u.full_name, u.id, a.month
                    ''', (household_id, year))
                else:
                    self._execute(cursor, '''
                        SELECT month, SUM(CAST(allocated_amount as REAL)) as total_allocated
                        FROM allocations
                        WHERE user_id = ? AND year = ?
                        GROUP BY month
                    ''', (user_id, year))
            
            alloc_rows = cursor.fetchall()
            
            # Build data structure
            data = []
            
            if is_admin:
                # Create dict of {(member, month): income}
                income_dict = {}
                for row in income_rows:
                    member = row['member'] if isinstance(row, dict) else row[0]
                    month = row['month'] if isinstance(row, dict) else row[2]
                    income = row['total_income'] if isinstance(row, dict) else row[3]
                    income_dict[(member, month)] = float(income or 0)
                
                # Create dict of {(member, month): allocated}
                alloc_dict = {}
                for row in alloc_rows:
                    member = row['member'] if isinstance(row, dict) else row[0]
                    month = row['month'] if isinstance(row, dict) else row[2]
                    allocated = row['total_allocated'] if isinstance(row, dict) else row[3]
                    alloc_dict[(member, month)] = float(allocated or 0)
                
                # Combine to calculate liquidity
                all_keys = set(income_dict.keys()) | set(alloc_dict.keys())
                for (member, month) in all_keys:
                    income = income_dict.get((member, month), 0)
                    allocated = alloc_dict.get((member, month), 0)
                    liquidity = income - allocated
                    data.append({'month': month, 'member': member, 'liquidity': liquidity})
            else:
                # For members
                income_dict = {}
                for row in income_rows:
                    month = row['month'] if isinstance(row, dict) else row[0]
                    income = row['total_income'] if isinstance(row, dict) else row[1]
                    income_dict[month] = float(income or 0)
                
                alloc_dict = {}
                for row in alloc_rows:
                    month = row['month'] if isinstance(row, dict) else row[0]
                    allocated = row['total_allocated'] if isinstance(row, dict) else row[1]
                    alloc_dict[month] = float(allocated or 0)
                
                all_months = set(income_dict.keys()) | set(alloc_dict.keys())
                for month in all_months:
                    income = income_dict.get(month, 0)
                    allocated = alloc_dict.get(month, 0)
                    liquidity = income - allocated
                    data.append({'month': int(month), 'liquidity': liquidity})
            
            return pd.DataFrame(data)
        except Exception as e:
            print(f"Error in get_monthly_liquidity_by_member_simple: {str(e)}")
            import traceback
            traceback.print_exc()
            return pd.DataFrame()
    
    
    def get_household_admin(self, household_id):
        """Get the admin user for a household"""
        try:
            cursor = self.conn.cursor()
            self._execute(cursor, '''
                SELECT id, full_name, email, role, household_id, relationship
                FROM users
                WHERE household_id = %s AND role = 'admin'
                LIMIT 1
            ''', (household_id,))
            
            result = cursor.fetchone()
            if result:
                return {
                    'id': result['id'] if isinstance(result, dict) else result[0],
                    'full_name': result['full_name'] if isinstance(result, dict) else result[1],
                    'email': result['email'] if isinstance(result, dict) else result[2],
                    'role': result['role'] if isinstance(result, dict) else result[3],
                    'household_id': result['household_id'] if isinstance(result, dict) else result[4],
                    'relationship': result['relationship'] if isinstance(result, dict) else result[5]
                }
            return None
        except Exception as e:
            print(f"Error getting household admin: {str(e)}")
            return None

    # ==================== TELEGRAM BOT INTEGRATION ====================

    def _migrate_telegram_tables(self):
        """Idempotently add Telegram columns and tables for PostgreSQL and SQLite"""
        try:
            cursor = self.conn.cursor()
            if self.use_postgres:
                self._execute(cursor, "ALTER TABLE public.users ADD COLUMN IF NOT EXISTS telegram_chat_id BIGINT UNIQUE")
                self._execute(cursor, """
                    CREATE TABLE IF NOT EXISTS public.telegram_link_tokens (
                        token TEXT PRIMARY KEY,
                        user_id INTEGER NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
                        expires_at TIMESTAMP NOT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                self._execute(cursor, """
                    CREATE TABLE IF NOT EXISTS public.pending_expenses (
                        chat_id BIGINT PRIMARY KEY,
                        user_id INTEGER NOT NULL REFERENCES public.users(id),
                        last_update_id BIGINT,
                        amount NUMERIC,
                        date TEXT,
                        category TEXT,
                        subcategory TEXT,
                        payment_mode TEXT,
                        payment_details TEXT,
                        comment TEXT,
                        awaiting_field TEXT,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                self._execute(cursor, "ALTER TABLE public.pending_expenses ADD COLUMN IF NOT EXISTS subcategory TEXT")
                self._execute(cursor, "ALTER TABLE public.pending_expenses ADD COLUMN IF NOT EXISTS payment_mode TEXT")
                self._execute(cursor, "ALTER TABLE public.pending_expenses ADD COLUMN IF NOT EXISTS spend_type TEXT")
            else:
                cursor.execute("PRAGMA table_info(users)")
                columns = [column[1] for column in cursor.fetchall()]
                if 'telegram_chat_id' not in columns:
                    cursor.execute("ALTER TABLE users ADD COLUMN telegram_chat_id INTEGER")
                cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_telegram_chat_id ON users(telegram_chat_id)")
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS telegram_link_tokens (
                        token TEXT PRIMARY KEY,
                        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                        expires_at TIMESTAMP NOT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS pending_expenses (
                        chat_id INTEGER PRIMARY KEY,
                        user_id INTEGER NOT NULL REFERENCES users(id),
                        last_update_id INTEGER,
                        amount REAL,
                        date TEXT,
                        category TEXT,
                        subcategory TEXT,
                        payment_mode TEXT,
                        payment_details TEXT,
                        comment TEXT,
                        awaiting_field TEXT,
                        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                cursor.execute("PRAGMA table_info(pending_expenses)")
                pe_cols = [column[1] for column in cursor.fetchall()]
                if 'subcategory' not in pe_cols:
                    cursor.execute("ALTER TABLE pending_expenses ADD COLUMN subcategory TEXT")
                if 'payment_mode' not in pe_cols:
                    cursor.execute("ALTER TABLE pending_expenses ADD COLUMN payment_mode TEXT")
                if 'spend_type' not in pe_cols:
                    cursor.execute("ALTER TABLE pending_expenses ADD COLUMN spend_type TEXT")
            self.conn.commit()
        except Exception as e:
            print(f"⚠️ Telegram migration error: {str(e)}")
            self.conn.rollback()

    def get_telegram_status(self, user_id):
        """Return whether a user has a linked Telegram chat ID"""
        try:
            self._ensure_connection()
            cursor = self.conn.cursor()
            self._execute(cursor, "SELECT telegram_chat_id FROM users WHERE id = ?", (user_id,))
            row = cursor.fetchone()
            chat_id = (row['telegram_chat_id'] if isinstance(row, dict) else row[0]) if row else None
            return {"connected": chat_id is not None, "telegram_chat_id": chat_id}
        except Exception as e:
            print(f"Error getting telegram status: {str(e)}")
            return {"connected": False, "telegram_chat_id": None}

    def create_telegram_link_token(self, user_id, token, expires_at):
        """Store a single-use Telegram link token with expiration"""
        try:
            self._ensure_connection()
            cursor = self.conn.cursor()
            self._execute(cursor, "DELETE FROM telegram_link_tokens WHERE expires_at < CURRENT_TIMESTAMP")
            self._execute(
                cursor,
                "INSERT INTO telegram_link_tokens (token, user_id, expires_at) VALUES (?, ?, ?)",
                (token, user_id, expires_at)
            )
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error creating telegram link token: {str(e)}")
            self.conn.rollback()
            return False

    def consume_telegram_link_token(self, token, chat_id):
        """Validate a link token, link chat_id to the user, and delete the token"""
        try:
            self._ensure_connection()
            cursor = self.conn.cursor()
            self._execute(
                cursor,
                "SELECT token, user_id, expires_at FROM telegram_link_tokens WHERE token = ?",
                (token,)
            )
            row = cursor.fetchone()
            if not row:
                return False, "Invalid or already used link token. Please generate a new one from the web app."

            user_id = row['user_id'] if isinstance(row, dict) else row[1]
            expires_at = row['expires_at'] if isinstance(row, dict) else row[2]
            if isinstance(expires_at, str):
                expires_dt = datetime.fromisoformat(expires_at)
            else:
                expires_dt = expires_at

            if expires_dt < datetime.utcnow():
                self._execute(cursor, "DELETE FROM telegram_link_tokens WHERE token = ?", (token,))
                self.conn.commit()
                return False, "This link token has expired. Please click Connect Telegram again in the web app."

            # Clear any previous user linked to this chat_id so chat_id remains unique
            self._execute(cursor, "UPDATE users SET telegram_chat_id = NULL WHERE telegram_chat_id = ?", (chat_id,))
            self._execute(cursor, "UPDATE users SET telegram_chat_id = ? WHERE id = ?", (chat_id, user_id))
            self._execute(cursor, "DELETE FROM telegram_link_tokens WHERE token = ?", (token,))
            self.conn.commit()

            self._execute(cursor, "SELECT id, email, full_name, role FROM users WHERE id = ?", (user_id,))
            user_row = cursor.fetchone()
            if user_row:
                return True, dict(user_row) if isinstance(user_row, dict) else {
                    "id": user_row[0], "email": user_row[1], "full_name": user_row[2], "role": user_row[3]
                }
            return True, {"id": user_id}
        except Exception as e:
            print(f"Error consuming telegram link token: {str(e)}")
            self.conn.rollback()
            return False, "Failed to link Telegram account due to a server error."

    def unlink_telegram(self, user_id):
        """Unlink Telegram chat_id for a user and clear any pending draft"""
        try:
            self._ensure_connection()
            cursor = self.conn.cursor()
            self._execute(cursor, "UPDATE users SET telegram_chat_id = NULL WHERE id = ?", (user_id,))
            self._execute(cursor, "DELETE FROM pending_expenses WHERE user_id = ?", (user_id,))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error unlinking telegram: {str(e)}")
            self.conn.rollback()
            return False

    def get_user_by_telegram_chat_id(self, chat_id):
        """Look up active user by linked Telegram chat_id"""
        try:
            self._ensure_connection()
            cursor = self.conn.cursor()
            self._execute(
                cursor,
                "SELECT id, household_id, email, full_name, role FROM users WHERE telegram_chat_id = ?",
                (chat_id,)
            )
            row = cursor.fetchone()
            if not row:
                return None
            if isinstance(row, dict):
                return row
            return {
                "id": row[0],
                "household_id": row[1],
                "email": row[2],
                "full_name": row[3],
                "role": row[4]
            }
        except Exception as e:
            print(f"Error looking up user by telegram_chat_id: {str(e)}")
            return None

    def get_pending_expense(self, chat_id):
        """Fetch active pending expense draft for a Telegram chat_id"""
        try:
            self._ensure_connection()
            cursor = self.conn.cursor()
            self._execute(
                cursor,
                """SELECT chat_id, user_id, last_update_id, amount, date, category, subcategory, payment_mode, payment_details, spend_type, comment, awaiting_field
                   FROM pending_expenses WHERE chat_id = ?""",
                (chat_id,)
            )
            row = cursor.fetchone()
            if not row:
                return None
            if isinstance(row, dict):
                return row
            return {
                "chat_id": row[0],
                "user_id": row[1],
                "last_update_id": row[2],
                "amount": row[3],
                "date": row[4],
                "category": row[5],
                "subcategory": row[6],
                "payment_mode": row[7],
                "payment_details": row[8],
                "spend_type": row[9],
                "comment": row[10],
                "awaiting_field": row[11]
            }
        except Exception as e:
            print(f"Error getting pending expense: {str(e)}")
            return None

    def upsert_pending_expense(
        self,
        chat_id,
        user_id,
        last_update_id=None,
        amount=None,
        date=None,
        category=None,
        subcategory=None,
        payment_mode=None,
        payment_details=None,
        spend_type=None,
        comment=None,
        awaiting_field=None
    ):
        """Insert or update a pending expense draft for a Telegram chat_id"""
        try:
            self._ensure_connection()
            cursor = self.conn.cursor()
            self._execute(
                cursor,
                """
                INSERT INTO pending_expenses
                    (chat_id, user_id, last_update_id, amount, date, category, subcategory, payment_mode, payment_details, spend_type, comment, awaiting_field, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(chat_id) DO UPDATE SET
                    user_id = excluded.user_id,
                    last_update_id = excluded.last_update_id,
                    amount = excluded.amount,
                    date = excluded.date,
                    category = excluded.category,
                    subcategory = excluded.subcategory,
                    payment_mode = excluded.payment_mode,
                    payment_details = excluded.payment_details,
                    spend_type = excluded.spend_type,
                    comment = excluded.comment,
                    awaiting_field = excluded.awaiting_field,
                    updated_at = CURRENT_TIMESTAMP
                """ if not self.use_postgres else """
                INSERT INTO public.pending_expenses
                    (chat_id, user_id, last_update_id, amount, date, category, subcategory, payment_mode, payment_details, spend_type, comment, awaiting_field, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP)
                ON CONFLICT (chat_id) DO UPDATE SET
                    user_id = EXCLUDED.user_id,
                    last_update_id = EXCLUDED.last_update_id,
                    amount = EXCLUDED.amount,
                    date = EXCLUDED.date,
                    category = EXCLUDED.category,
                    subcategory = EXCLUDED.subcategory,
                    payment_mode = EXCLUDED.payment_mode,
                    payment_details = EXCLUDED.payment_details,
                    spend_type = EXCLUDED.spend_type,
                    comment = EXCLUDED.comment,
                    awaiting_field = EXCLUDED.awaiting_field,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (chat_id, user_id, last_update_id, amount, date, category, subcategory, payment_mode, payment_details, spend_type, comment, awaiting_field)
            )
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error upserting pending expense: {str(e)}")
            self.conn.rollback()
            return False

    def delete_pending_expense(self, chat_id):
        """Delete any active pending expense draft for a Telegram chat_id"""
        try:
            self._ensure_connection()
            cursor = self.conn.cursor()
            self._execute(cursor, "DELETE FROM pending_expenses WHERE chat_id = ?", (chat_id,))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error deleting pending expense: {str(e)}")
            self.conn.rollback()
            return False

    def get_user_distinct_categories(self, user_id):
        """Return distinct existing categories from expenses for a user"""
        try:
            self._ensure_connection()
            cursor = self.conn.cursor()
            self._execute(
                cursor,
                "SELECT DISTINCT category FROM expenses WHERE user_id = ? AND category IS NOT NULL AND TRIM(category) != '' ORDER BY category ASC",
                (user_id,)
            )
            rows = cursor.fetchall()
            return [r['category'] if isinstance(r, dict) else r[0] for r in rows]
        except Exception as e:
            print(f"Error getting distinct categories: {str(e)}")
            return []

    DEFAULT_SUBCATEGORIES = [
        "Investment",
        "School Fee",
        "Rent",
        "Maintenance",
        "Grocery - Online",
        "Grocery - Offline",
        "Food - Online",
        "Food - Offline",
        "Shopping - Online",
        "Shopping - Offline",
        "Mobile",
        "OTT",
        "Electricity",
        "Internet",
        "Others",
        "Miscalaneous",
    ]

    USER_SEED_PAYMENT_DETAILS = {
        "bossvino@gmail.com": [
            "Axis Bank Rewards",
            "Axis Bank Cashback",
            "Flipkart Axis Bank",
            "ICICI Bank Coral",
            "CUB RuPay Platinum",
            "Paytm SBI",
            "Swiggy HDFC Bank",
            "Uni YES Bank",
            "Kotak Air+",
            "Standard Chartered Manhattan",
        ],
        "padmapriyaaruna@gmail.com": [
            "HDFC - Millenia",
            "HDFC - Tata Neu",
        ],
    }

    def _init_subcategories_and_payment_details_seed(self):
        """Create and seed global subcategories and user-specific payment details tables."""
        try:
            cursor = self.conn.cursor()
            id_type = "SERIAL PRIMARY KEY" if self.use_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"

            cursor.execute(f"""
                CREATE TABLE IF NOT EXISTS subcategories (
                    id {id_type},
                    name TEXT NOT NULL,
                    created_by_user_id INTEGER,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            cursor.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_subcategories_name_lower ON subcategories (LOWER(name))"
            )

            cursor.execute(f"""
                CREATE TABLE IF NOT EXISTS user_payment_details (
                    id {id_type},
                    user_id INTEGER NOT NULL,
                    detail_name TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            cursor.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_user_payment_details_uid_lower ON user_payment_details (user_id, LOWER(detail_name))"
            )

            for sub_name in self.DEFAULT_SUBCATEGORIES:
                self._execute(
                    cursor,
                    "SELECT id FROM subcategories WHERE LOWER(name) = LOWER(?)",
                    (sub_name,),
                )
                if not cursor.fetchone():
                    self._execute(
                        cursor,
                        "INSERT INTO subcategories (name, created_by_user_id) VALUES (?, NULL)",
                        (sub_name,),
                    )

            for email, cards in self.USER_SEED_PAYMENT_DETAILS.items():
                self._execute(
                    cursor,
                    "SELECT id FROM users WHERE LOWER(email) = LOWER(?)",
                    (email,),
                )
                u_row = cursor.fetchone()
                if u_row:
                    uid = u_row['id'] if isinstance(u_row, dict) else u_row[0]
                    for card in cards:
                        self._execute(
                            cursor,
                            "SELECT id FROM user_payment_details WHERE user_id = ? AND LOWER(detail_name) = LOWER(?)",
                            (uid, card),
                        )
                        if not cursor.fetchone():
                            self._execute(
                                cursor,
                                "INSERT INTO user_payment_details (user_id, detail_name) VALUES (?, ?)",
                                (uid, card),
                            )

            self.conn.commit()
        except Exception as e:
            print(f"Error seeding subcategories/payment details: {str(e)}")
            try:
                self.conn.rollback()
            except Exception:
                pass

    def ensure_global_subcategory(self, name, user_id=None):
        """Persist a custom subcategory globally so all users see it."""
        cleaned = (name or "").strip()
        if not cleaned:
            return False
        try:
            self._ensure_connection()
            cursor = self.conn.cursor()
            self._execute(
                cursor,
                "SELECT id FROM subcategories WHERE LOWER(name) = LOWER(?)",
                (cleaned,),
            )
            if not cursor.fetchone():
                self._execute(
                    cursor,
                    "INSERT INTO subcategories (name, created_by_user_id) VALUES (?, ?)",
                    (cleaned, user_id),
                )
                self.conn.commit()
            return True
        except Exception as e:
            print(f"Error ensuring global subcategory: {str(e)}")
            try:
                self.conn.rollback()
            except Exception:
                pass
            return False

    def ensure_user_payment_detail(self, user_id, detail_name):
        """Persist a custom payment detail for the given user only."""
        cleaned = (detail_name or "").strip()
        if not cleaned or not user_id:
            return False
        try:
            self._ensure_connection()
            cursor = self.conn.cursor()
            self._execute(
                cursor,
                "SELECT id FROM user_payment_details WHERE user_id = ? AND LOWER(detail_name) = LOWER(?)",
                (user_id, cleaned),
            )
            if not cursor.fetchone():
                self._execute(
                    cursor,
                    "INSERT INTO user_payment_details (user_id, detail_name) VALUES (?, ?)",
                    (user_id, cleaned),
                )
                self.conn.commit()
            return True
        except Exception as e:
            print(f"Error ensuring user payment detail: {str(e)}")
            try:
                self.conn.rollback()
            except Exception:
                pass
            return False

    def get_user_distinct_subcategories(self, user_id):
        """Return global subcategories (pre-seeded + custom added by any user)."""
        try:
            self._ensure_connection()
            cursor = self.conn.cursor()
            seen = set()
            merged = []

            def _add(val):
                c = (val or "").strip()
                if c and c.lower() not in seen:
                    seen.add(c.lower())
                    merged.append(c)

            for d in self.DEFAULT_SUBCATEGORIES:
                _add(d)

            self._execute(cursor, "SELECT name FROM subcategories ORDER BY id ASC")
            for r in cursor.fetchall():
                _add(r['name'] if isinstance(r, dict) else r[0])

            self._execute(
                cursor,
                "SELECT DISTINCT subcategory FROM expenses WHERE subcategory IS NOT NULL AND TRIM(subcategory) != '' ORDER BY subcategory ASC",
            )
            for r in cursor.fetchall():
                _add(r['subcategory'] if isinstance(r, dict) else r[0])

            return merged
        except Exception as e:
            print(f"Error getting distinct subcategories: {str(e)}")
            return list(self.DEFAULT_SUBCATEGORIES)

    def get_user_distinct_payment_details(self, user_id, limit=50):
        """Return user-specific payment details: Allocation banks + seeded/custom user cards + user's expense payment_details."""
        try:
            self._ensure_connection()
            cursor = self.conn.cursor()
            seen = set()
            merged = []

            def _add(val):
                c = (val or "").strip()
                if c and c.lower() not in seen:
                    seen.add(c.lower())
                    merged.append(c)

            # 1. User's banks used in Allocations tab
            self._execute(
                cursor,
                """SELECT DISTINCT COALESCE(NULLIF(TRIM(a.bank_name), ''), b.name) AS bank_label
                   FROM allocations a
                   LEFT JOIN banks b ON a.bank_id = b.id
                   WHERE a.user_id = ?
                     AND COALESCE(NULLIF(TRIM(a.bank_name), ''), b.name) IS NOT NULL
                   ORDER BY bank_label ASC""",
                (user_id,),
            )
            for r in cursor.fetchall():
                _add(r['bank_label'] if isinstance(r, dict) else r[0])

            # 2. User-specific seeded + custom payment details
            self._execute(
                cursor,
                "SELECT detail_name FROM user_payment_details WHERE user_id = ? ORDER BY id ASC",
                (user_id,),
            )
            for r in cursor.fetchall():
                _add(r['detail_name'] if isinstance(r, dict) else r[0])

            # Also check email-based seed in case user registered after init
            self._execute(cursor, "SELECT email FROM users WHERE id = ?", (user_id,))
            u_row = cursor.fetchone()
            if u_row:
                email = (u_row['email'] if isinstance(u_row, dict) else u_row[0] or "").strip().lower()
                for card in self.USER_SEED_PAYMENT_DETAILS.get(email, []):
                    _add(card)

            # 3. User's own historical expense payment_details
            self._execute(
                cursor,
                """SELECT payment_details
                   FROM expenses
                   WHERE user_id = ? AND payment_details IS NOT NULL AND TRIM(payment_details) != ''
                   GROUP BY payment_details
                   ORDER BY MAX(id) DESC
                   LIMIT ?""",
                (user_id, limit),
            )
            for r in cursor.fetchall():
                _add(r['payment_details'] if isinstance(r, dict) else r[0])

            return merged[:limit] if limit else merged
        except Exception as e:
            print(f"Error getting distinct payment_details: {str(e)}")
            return []

    def add_telegram_expense(
        self,
        user_id,
        date_str,
        category,
        amount,
        comment=None,
        payment_details=None,
        subcategory=None,
        payment_mode=None,
        spend_type=None
    ):
        """Insert a completed Telegram expense with explicit year and month"""
        try:
            self._ensure_connection()
            parsed_date = datetime.strptime(date_str, "%Y-%m-%d")
            year = parsed_date.year
            month = parsed_date.month
            cursor = self.conn.cursor()
            self._execute(
                cursor,
                """INSERT INTO expenses (user_id, date, category, subcategory, amount, comment, year, month, payment_mode, payment_details, spend_type)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (user_id, date_str, category, subcategory, float(amount), comment, year, month, payment_mode, payment_details, spend_type)
            )
            self.conn.commit()
            if subcategory and str(subcategory).strip():
                self.ensure_global_subcategory(str(subcategory).strip(), user_id)
            if payment_details and str(payment_details).strip():
                self.ensure_user_payment_detail(user_id, str(payment_details).strip())
            self.recalculate_allocation_spent(user_id, category, year, month)
            return True
        except Exception as e:
            print(f"Error adding telegram expense: {str(e)}")
            self.conn.rollback()
            return False

    def get_balance_sheet_data(self, user_id):
        """Return year -> {yearly_cumulative: [...], months: {month_str: [...]}} with category-level Allocated | Spent | Balance matching Allocations tab."""
        try:
            self._ensure_connection()
            cursor = self.conn.cursor()

            def _col(row, key, idx):
                return row[key] if isinstance(row, dict) else row[idx]

            # 1. Allocations per (year, month, category)
            alloc_map = {}
            self._execute(
                cursor,
                """SELECT year, month, category, COALESCE(SUM(allocated_amount), 0) AS total_alloc
                   FROM allocations
                   WHERE user_id = ?
                   GROUP BY year, month, category""",
                (user_id,)
            )
            for row in cursor.fetchall():
                yr_val = _col(row, "year", 0)
                mo_val = _col(row, "month", 1)
                cat_val = _col(row, "category", 2)
                tot_val = _col(row, "total_alloc", 3)
                if yr_val is None or mo_val is None or not cat_val:
                    continue
                key = (int(yr_val), int(mo_val), str(cat_val))
                alloc_map[key] = alloc_map.get(key, 0.0) + float(tot_val or 0.0)

            # 2. Expenses per (year, month, category) parsed from date (matching get_all_allocations)
            spent_map = {}
            self._execute(
                cursor,
                """SELECT date, year, month, category, amount
                   FROM expenses
                   WHERE user_id = ?""",
                (user_id,)
            )
            for row in cursor.fetchall():
                dt_val = _col(row, "date", 0)
                yr = _col(row, "year", 1)
                mo = _col(row, "month", 2)
                cat_val = _col(row, "category", 3)
                amt = _col(row, "amount", 4)

                parsed_yr, parsed_mo = None, None
                if dt_val:
                    dt_str = str(dt_val)
                    if len(dt_str) >= 7 and dt_str[4] == '-':
                        try:
                            parsed_yr = int(dt_str[:4])
                            parsed_mo = int(dt_str[5:7])
                        except ValueError:
                            parsed_yr, parsed_mo = None, None
                if parsed_yr is None or parsed_mo is None:
                    if yr is not None and mo is not None:
                        parsed_yr, parsed_mo = int(yr), int(mo)

                if parsed_yr is None or parsed_mo is None or not cat_val:
                    continue
                key = (parsed_yr, parsed_mo, str(cat_val))
                spent_map[key] = spent_map.get(key, 0.0) + float(amt or 0.0)

            all_keys = sorted(set(alloc_map.keys()) | set(spent_map.keys()))
            if not all_keys:
                return {}

            years_set = sorted({k[0] for k in all_keys}, reverse=True)
            result = {}
            for yr in years_set:
                yr_keys = [k for k in all_keys if k[0] == yr]
                months_set = sorted({k[1] for k in yr_keys})
                months_dict = {}
                yearly_cat_totals = {}

                for mo in months_set:
                    mo_keys = sorted([k for k in yr_keys if k[1] == mo], key=lambda x: x[2].lower())
                    mo_rows = []
                    for _, _, cat in mo_keys:
                        alloc_val = round(alloc_map.get((yr, mo, cat), 0.0), 2)
                        spent_val = round(spent_map.get((yr, mo, cat), 0.0), 2)
                        bal_val = round(alloc_val - spent_val, 2)
                        mo_rows.append({
                            "category": cat,
                            "allocated": alloc_val,
                            "spent": spent_val,
                            "balance": bal_val,
                        })
                        if cat not in yearly_cat_totals:
                            yearly_cat_totals[cat] = {"allocated": 0.0, "spent": 0.0}
                        yearly_cat_totals[cat]["allocated"] += alloc_val
                        yearly_cat_totals[cat]["spent"] += spent_val
                    months_dict[str(mo)] = mo_rows

                yearly_cumulative = []
                for cat in sorted(yearly_cat_totals.keys(), key=lambda c: c.lower()):
                    t_alloc = round(yearly_cat_totals[cat]["allocated"], 2)
                    t_spent = round(yearly_cat_totals[cat]["spent"], 2)
                    yearly_cumulative.append({
                        "category": cat,
                        "allocated": t_alloc,
                        "spent": t_spent,
                        "balance": round(t_alloc - t_spent, 2),
                    })

                result[str(yr)] = {
                    "yearly_cumulative": yearly_cumulative,
                    "months": months_dict,
                }

            return result
        except Exception as e:
            print(f"Error getting balance sheet data: {str(e)}")
            try:
                self.conn.rollback()
            except Exception:
                pass
            return {}

    def get_household_balance_sheet(self, household_id, requesting_user_id, is_admin):
        """Return member-wise balance sheet list. Admins see all household members; members see only self."""
        try:
            if not is_admin:
                user_info = self.get_user_by_id(requesting_user_id)
                full_name = (user_info.get("full_name") if user_info else None) or "Self"
                years_map = self.get_balance_sheet_data(requesting_user_id)
                return [{
                    "user_id": int(requesting_user_id),
                    "full_name": full_name,
                    "role": user_info.get("role", "member") if user_info else "member",
                    "relationship": user_info.get("relationship", "") if user_info else "",
                    "is_self": True,
                    "years": years_map,
                }]

            members_df = self.get_household_members(household_id)
            if members_df.empty:
                return []

            results = []
            for _, row in members_df.iterrows():
                mid = int(row["id"])
                is_self = (mid == int(requesting_user_id))
                is_active = bool(row.get("is_active", True))
                if not is_active and not is_self:
                    continue
                years_map = self.get_balance_sheet_data(mid)
                results.append({
                    "user_id": mid,
                    "full_name": row.get("full_name") or row.get("email") or f"Member {mid}",
                    "role": row.get("role", "member"),
                    "relationship": row.get("relationship") or "",
                    "is_self": is_self,
                    "years": years_map,
                })

            results.sort(key=lambda m: (0 if m["is_self"] else 1, str(m["full_name"]).lower()))
            return results
        except Exception as e:
            print(f"Error getting household balance sheet: {str(e)}")
            return []

    # ==================== BANK MASTER & BANK BALANCE ====================

    def _init_bank_schema_and_seed(self):
        """Ensure banks, bank_balance_adjustments, and bank columns exist and seed Indian banks."""
        try:
            self._ensure_connection()
            cursor = self.conn.cursor()
            id_type = "SERIAL PRIMARY KEY" if self.use_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
            num_type = "NUMERIC" if self.use_postgres else "REAL"

            cursor.execute(f'''
                CREATE TABLE IF NOT EXISTS banks (
                    id {id_type},
                    name TEXT NOT NULL,
                    created_by_user_id INTEGER,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            try:
                cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_banks_name_lower ON banks (LOWER(name))")
            except Exception:
                if self.use_postgres:
                    self.conn.rollback()

            cursor.execute(f'''
                CREATE TABLE IF NOT EXISTS bank_balance_adjustments (
                    id {id_type},
                    user_id INTEGER NOT NULL,
                    year INTEGER NOT NULL,
                    bank_id INTEGER NOT NULL,
                    adjustment_type TEXT NOT NULL,
                    amount {num_type} NOT NULL DEFAULT 0,
                    reason TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')

            for tbl in ("income", "allocations"):
                if self.use_postgres:
                    cursor.execute(f"ALTER TABLE {tbl} ADD COLUMN IF NOT EXISTS bank_id INTEGER")
                    cursor.execute(f"ALTER TABLE {tbl} ADD COLUMN IF NOT EXISTS bank_name TEXT")
                else:
                    cursor.execute(f"PRAGMA table_info({tbl})")
                    cols = [c[1] for c in cursor.fetchall()]
                    if "bank_id" not in cols:
                        cursor.execute(f"ALTER TABLE {tbl} ADD COLUMN bank_id INTEGER")
                    if "bank_name" not in cols:
                        cursor.execute(f"ALTER TABLE {tbl} ADD COLUMN bank_name TEXT")

            major_indian_banks = [
                "SBI", "HDFC Bank", "ICICI Bank", "Axis Bank", "Kotak Mahindra Bank",
                "Punjab National Bank", "Bank of Baroda", "Canara Bank", "Union Bank of India",
                "Indian Bank", "IndusInd Bank", "IDFC FIRST Bank", "Yes Bank", "Federal Bank",
                "City Union Bank", "Karur Vysya Bank", "South Indian Bank", "RBL Bank",
                "Bandhan Bank", "Indian Overseas Bank", "UCO Bank", "Central Bank of India",
                "Bank of India", "IDBI Bank", "Bank of Maharashtra", "Punjab & Sind Bank",
                "Karnataka Bank", "Tamilnad Mercantile Bank",
            ]
            self._execute(cursor, "SELECT LOWER(name) AS lname FROM banks")
            existing = {
                (r["lname"] if isinstance(r, dict) else r[0])
                for r in cursor.fetchall()
                if (r["lname"] if isinstance(r, dict) else r[0])
            }
            for bname in major_indian_banks:
                if bname.lower() not in existing:
                    self._execute(cursor, "INSERT INTO banks (name) VALUES (?)", (bname,))
                    existing.add(bname.lower())

            self.conn.commit()
        except Exception as e:
            print(f"Error initializing bank schema: {str(e)}")
            try:
                self.conn.rollback()
            except Exception:
                pass

    def get_banks(self):
        """Return all banks ordered alphabetically."""
        try:
            self._init_bank_schema_and_seed()
            cursor = self.conn.cursor()
            self._execute(cursor, "SELECT id, name FROM banks ORDER BY LOWER(name) ASC")
            rows = cursor.fetchall()
            return [
                {
                    "id": int(r["id"] if isinstance(r, dict) else r[0]),
                    "name": str(r["name"] if isinstance(r, dict) else r[1]),
                }
                for r in rows
            ]
        except Exception as e:
            print(f"Error fetching banks: {str(e)}")
            return []

    def get_or_create_bank(self, name, user_id=None):
        """Find existing bank case-insensitively or create a new custom bank."""
        clean = " ".join(str(name or "").split()).strip()
        if not clean:
            return None
        try:
            self._init_bank_schema_and_seed()
            cursor = self.conn.cursor()
            self._execute(cursor, "SELECT id, name FROM banks WHERE LOWER(name) = LOWER(?)", (clean,))
            row = cursor.fetchone()
            if row:
                return {
                    "id": int(row["id"] if isinstance(row, dict) else row[0]),
                    "name": str(row["name"] if isinstance(row, dict) else row[1]),
                }
            if self.use_postgres:
                self._execute(
                    cursor,
                    "INSERT INTO banks (name, created_by_user_id) VALUES (?, ?) RETURNING id, name",
                    (clean, user_id),
                )
                created = cursor.fetchone()
                self.conn.commit()
                return {
                    "id": int(created["id"] if isinstance(created, dict) else created[0]),
                    "name": str(created["name"] if isinstance(created, dict) else created[1]),
                }
            self._execute(
                cursor,
                "INSERT INTO banks (name, created_by_user_id) VALUES (?, ?)",
                (clean, user_id),
            )
            self.conn.commit()
            return {"id": int(cursor.lastrowid), "name": clean}
        except Exception as e:
            print(f"Error in get_or_create_bank: {str(e)}")
            try:
                self.conn.rollback()
            except Exception:
                pass
            return None

    def add_bank_adjustment(self, user_id, year, bank_id, adjustment_type, amount, reason):
        """Record a bank balance adjustment (DEBT, ADHOC_ADD, ADHOC_SUB) with a required reason."""
        try:
            self._init_bank_schema_and_seed()
            cursor = self.conn.cursor()
            self._execute(
                cursor,
                """INSERT INTO bank_balance_adjustments
                   (user_id, year, bank_id, adjustment_type, amount, reason)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (int(user_id), int(year), int(bank_id), str(adjustment_type).upper(), float(amount), str(reason).strip()),
            )
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error adding bank adjustment: {str(e)}")
            try:
                self.conn.rollback()
            except Exception:
                pass
            return False

    def get_bank_balance_summary(self, user_id, year):
        """Compute year-wise bank balances with prior-year carry forward and adjustment audit log."""
        try:
            self._init_bank_schema_and_seed()
            target_yr = int(year)
            cursor = self.conn.cursor()

            def _col(row, key, idx):
                return row[key] if isinstance(row, dict) else row[idx]

            banks_list = self.get_banks()
            bank_by_id = {b["id"]: b["name"] for b in banks_list}
            bank_by_lower = {b["name"].lower(): b["id"] for b in banks_list}

            # Allocations per (bank_id, year) (Income bank accounts are excluded from Bank Balance)
            alloc_map = {}
            years_seen = {target_yr}
            self._execute(
                cursor,
                "SELECT year, allocated_amount, bank_id, bank_name FROM allocations WHERE user_id = ?",
                (user_id,),
            )
            for r in cursor.fetchall():
                yr = _col(r, "year", 0)
                amt = float(_col(r, "allocated_amount", 1) or 0.0)
                bid = _col(r, "bank_id", 2)
                bname = _col(r, "bank_name", 3)
                if not bid and bname:
                    bid = bank_by_lower.get(str(bname).strip().lower())
                if not bid or yr is None:
                    continue
                yr = int(yr)
                years_seen.add(yr)
                alloc_map[(int(bid), yr)] = alloc_map.get((int(bid), yr), 0.0) + amt

            # Adjustments per (bank_id, year, type) + log for target_yr
            adj_map = {}
            adj_logs = []
            self._execute(
                cursor,
                """SELECT a.id, a.year, a.bank_id, b.name AS bank_name, a.adjustment_type, a.amount, a.reason, a.created_at
                   FROM bank_balance_adjustments a
                   JOIN banks b ON b.id = a.bank_id
                   WHERE a.user_id = ?
                   ORDER BY a.created_at DESC, a.id DESC""",
                (user_id,),
            )
            for r in cursor.fetchall():
                aid = int(_col(r, "id", 0))
                yr = int(_col(r, "year", 1))
                bid = int(_col(r, "bank_id", 2))
                bname = str(_col(r, "bank_name", 3))
                atype = str(_col(r, "adjustment_type", 4)).upper()
                amt = float(_col(r, "amount", 5) or 0.0)
                reason = str(_col(r, "reason", 6))
                created_at = str(_col(r, "created_at", 7) or "")[:19]
                years_seen.add(yr)
                adj_map[(bid, yr, atype)] = adj_map.get((bid, yr, atype), 0.0) + amt
                if yr == target_yr:
                    adj_logs.append({
                        "id": aid,
                        "year": yr,
                        "bank_id": bid,
                        "bank_name": bname,
                        "adjustment_type": atype,
                        "amount": round(amt, 2),
                        "reason": reason,
                        "created_at": created_at,
                    })

            active_bank_ids = sorted(
                {k[0] for k in alloc_map} | {k[0] for k in adj_map},
                key=lambda bid: bank_by_id.get(bid, "").lower(),
            )
            sorted_years = sorted(y for y in years_seen if y <= target_yr)
            rows = []

            for bid in active_bank_ids:
                prev_closing = 0.0
                yr_data = None
                for yr in sorted_years:
                    net_flow = alloc_map.get((bid, yr), 0.0)
                    cum_val = prev_closing + net_flow
                    debt = adj_map.get((bid, yr, "DEBT"), 0.0)
                    adhoc_add = adj_map.get((bid, yr, "ADHOC_ADD"), 0.0)
                    adhoc_sub = adj_map.get((bid, yr, "ADHOC_SUB"), 0.0)
                    curr_bal = (cum_val + adhoc_add) - (debt + adhoc_sub)
                    if yr == target_yr:
                        yr_data = {
                            "bank_id": bid,
                            "bank_name": bank_by_id.get(bid, f"Bank #{bid}"),
                            "bal_car_prev_yr": round(prev_closing, 2),
                            "net_flow": round(net_flow, 2),
                            "cumulative_value": round(cum_val, 2),
                            "curr_yr_bal": round(curr_bal, 2),
                            "debt": round(debt, 2),
                            "add_adhoc_amt": round(adhoc_add, 2),
                            "adhoc_amt_sub": round(adhoc_sub, 2),
                        }
                    prev_closing = curr_bal
                if yr_data is not None:
                    rows.append(yr_data)

            return {
                "year": target_yr,
                "available_years": sorted(years_seen, reverse=True),
                "rows": rows,
                "adjustments": adj_logs,
            }
        except Exception as e:
            print(f"Error computing bank balance summary: {str(e)}")
            import traceback
            traceback.print_exc()
            return {"year": int(year), "available_years": [int(year)], "rows": [], "adjustments": []}
