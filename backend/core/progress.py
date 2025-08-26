"""
Progress tracking utilities for real-time analysis updates
"""

import asyncio
import threading
import atexit
from typing import Dict, Optional, Callable
from threading import Lock
import uuid

class ProgressTracker:
    """Thread-safe progress tracker for analysis operations"""
    
    def __init__(self):
        self._progress: Dict[str, Dict] = {}
        self._lock = Lock()
        self._callbacks: Dict[str, Callable] = {}
        self._cleanup_registered = False
        
        # Register cleanup on exit
        if not self._cleanup_registered:
            atexit.register(self.cleanup_all_sessions)
            self._cleanup_registered = True
    
    def create_session(self) -> str:
        """Create a new progress tracking session"""
        session_id = str(uuid.uuid4())
        with self._lock:
            self._progress[session_id] = {
                "current": 0,
                "total": 0,
                "percentage": 0,
                "description": "Starting...",
                "completed": False
            }
        return session_id
    
    def update_progress(self, session_id: str, current: int, total: int, description: str = ""):
        """Update progress for a session"""
        with self._lock:
            if session_id in self._progress:
                percentage = int((current / total) * 100) if total > 0 else 0
                self._progress[session_id].update({
                    "current": current,
                    "total": total,
                    "percentage": percentage,
                    "description": description,
                    "completed": current >= total
                })
                
                # Call callback if registered
                if session_id in self._callbacks:
                    try:
                        self._callbacks[session_id](self._progress[session_id])
                    except Exception as e:
                        print(f"Progress callback error: {e}")
    
    def get_progress(self, session_id: str) -> Optional[Dict]:
        """Get current progress for a session"""
        with self._lock:
            return self._progress.get(session_id, None)
    
    def complete_session(self, session_id: str):
        """Mark a session as completed"""
        with self._lock:
            if session_id in self._progress:
                self._progress[session_id]["completed"] = True
                self._progress[session_id]["percentage"] = 100
    
    def cleanup_session(self, session_id: str):
        """Clean up a completed session"""
        with self._lock:
            self._progress.pop(session_id, None)
            self._callbacks.pop(session_id, None)
    
    def cleanup_all_sessions(self):
        """Clean up all sessions - called on exit"""
        with self._lock:
            self._progress.clear()
            self._callbacks.clear()
    
    def register_callback(self, session_id: str, callback: Callable):
        """Register a callback for progress updates"""
        self._callbacks[session_id] = callback

# Global progress tracker instance
progress_tracker = ProgressTracker()


class TQDMProgressCapture:
    """Custom tqdm class that captures progress for web streaming"""
    
    def __init__(self, session_id: str, iterable, *args, **kwargs):
        from tqdm import tqdm
        self.session_id = session_id
        self.iterable = iterable
        self.tqdm_instance = tqdm(iterable, *args, **kwargs)
        self.last_n = 0
        self._completed = False
        
    def __enter__(self):
        return self
        
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Ensure proper cleanup on context manager exit"""
        try:
            if self.tqdm_instance:
                self.tqdm_instance.close()
        except:
            pass
        
        if not self._completed:
            progress_tracker.complete_session(self.session_id)
            self._completed = True
        
    def __iter__(self):
        try:
            for item in self.tqdm_instance:
                self.last_n += 1
                # Update global progress tracker
                progress_tracker.update_progress(
                    self.session_id,
                    current=self.last_n,
                    total=self.tqdm_instance.total or len(self.iterable) if hasattr(self.iterable, '__len__') else 1,
                    description=self.tqdm_instance.desc or "Processing..."
                )
                yield item
        finally:
            if not self._completed:
                progress_tracker.complete_session(self.session_id)
                self._completed = True
    
    def update(self, n: int = 1):
        """Update progress and notify tracker"""
        if self.tqdm_instance:
            self.tqdm_instance.update(n)
            self.last_n += n
            
            # Update global progress tracker
            progress_tracker.update_progress(
                self.session_id,
                current=self.last_n,
                total=self.tqdm_instance.total or 1,
                description=self.tqdm_instance.desc or "Processing..."
            )
        
    def set_description(self, desc: str):
        """Set progress description"""
        if self.tqdm_instance:
            self.tqdm_instance.set_description(desc)
