"""Session management with SQLite persistence."""

import aiosqlite
import json
from typing import Optional, Dict, Any
from datetime import datetime
from pathlib import Path
from loguru import logger

from ..config.settings import settings


class SessionManager:
    """Manages user sessions with SQLite storage."""
    
    def __init__(self, db_path: Path = settings.session_db_path):
        self.db_path = db_path
    
    async def initialize(self):
        """Create database schema if it doesn't exist."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    state TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            await db.commit()
        
        logger.info(f"Session database initialized: {self.db_path}")
    
    async def create_session(self, session_id: str, initial_state: Dict[str, Any]):
        """Create a new session."""
        now = datetime.utcnow().isoformat()
        state_json = json.dumps(initial_state)
        
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO sessions (session_id, state, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (session_id, state_json, now, now)
            )
            await db.commit()
        
        logger.info(f"Created session: {session_id}")
    
    async def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve session state."""
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute(
                "SELECT state FROM sessions WHERE session_id = ?",
                (session_id,)
            ) as cursor:
                row = await cursor.fetchone()
                
                if row:
                    return json.loads(row[0])
                return None
    
    async def update_session(self, session_id: str, state: Dict[str, Any]):
        """Update session state."""
        now = datetime.utcnow().isoformat()
        state_json = json.dumps(state)
        
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                UPDATE sessions 
                SET state = ?, updated_at = ?
                WHERE session_id = ?
                """,
                (state_json, now, session_id)
            )
            await db.commit()
        
        logger.debug(f"Updated session: {session_id}")
    
    async def delete_session(self, session_id: str):
        """Delete a session."""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "DELETE FROM sessions WHERE session_id = ?",
                (session_id,)
            )
            await db.commit()
        
        logger.info(f"Deleted session: {session_id}")
