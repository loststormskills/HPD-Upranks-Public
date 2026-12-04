import sqlite3
import time

DB_NAME = "bot_data.db"

def get_connection():
    return sqlite3.connect(DB_NAME)

def init_db():
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS users (
                discord_id INTEGER PRIMARY KEY,
                streak INTEGER DEFAULT 0,
                loa_until INTEGER DEFAULT 0,
                last_uprank INTEGER DEFAULT 0,
                consecutive_active_weeks INTEGER DEFAULT 0,
                inactivity_warnings INTEGER DEFAULT 0
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS shifts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                discord_id INTEGER,
                start_time INTEGER,
                end_time INTEGER DEFAULT 0,
                duration INTEGER DEFAULT 0,
                paused_at INTEGER DEFAULT 0,
                paused_total INTEGER DEFAULT 0,
                shift_type TEXT DEFAULT 'Hamburg Police Department',
                FOREIGN KEY (discord_id) REFERENCES users (discord_id)
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS loa_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                discord_id INTEGER,
                reason TEXT,
                duration_days INTEGER,
                loa_until INTEGER,
                status TEXT DEFAULT 'pending',
                request_message_id INTEGER,
                requested_at INTEGER,
                approved_at INTEGER DEFAULT 0
            )
        ''')
        migrations = [
            ("shifts", "paused_at", "INTEGER DEFAULT 0"),
            ("shifts", "paused_total", "INTEGER DEFAULT 0"),
            ("shifts", "shift_type", "TEXT DEFAULT 'Hamburg Police Department'"),
            ("loa_requests", "approved_at", "INTEGER DEFAULT 0"),
            ("users", "consecutive_active_weeks", "INTEGER DEFAULT 0"),
            ("users", "inactivity_warnings", "INTEGER DEFAULT 0"),
            ("users", "notify_inactive_dm", "INTEGER DEFAULT 0"),
            ("users", "hide_age_group", "INTEGER DEFAULT 0"),
            ("users", "saved_age_group_role_id", "INTEGER DEFAULT NULL"),
            ("users", "age_verification_done", "INTEGER DEFAULT 0"),
        ]
        for table, column, col_type in migrations:
            try:
                cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")
            except sqlite3.OperationalError:
                pass
        conn.commit()

def ensure_user(discord_id: int):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('INSERT OR IGNORE INTO users (discord_id) VALUES (?)', (discord_id,))
        conn.commit()

def get_user(discord_id: int):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT streak, loa_until, last_uprank, consecutive_active_weeks, inactivity_warnings FROM users WHERE discord_id = ?', (discord_id,))
        return cursor.fetchone()

def update_streak(discord_id: int, streak_change: int):
    ensure_user(discord_id)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('UPDATE users SET streak = streak + ? WHERE discord_id = ?', (streak_change, discord_id))
        conn.commit()

def set_streak(discord_id: int, streak: int):
    ensure_user(discord_id)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('UPDATE users SET streak = ? WHERE discord_id = ?', (streak, discord_id))
        conn.commit()

def set_loa(discord_id: int, loa_until: int):
    ensure_user(discord_id)
    with get_connection() as conn:
        cursor = conn.cursor()
        if loa_until > 0:
            cursor.execute('UPDATE users SET loa_until = ?, streak = 0 WHERE discord_id = ?', (loa_until, discord_id))
        else:
            cursor.execute('UPDATE users SET loa_until = ? WHERE discord_id = ?', (loa_until, discord_id))
        conn.commit()

def set_consecutive_active_weeks(discord_id: int, weeks: int):
    ensure_user(discord_id)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('UPDATE users SET consecutive_active_weeks = ? WHERE discord_id = ?', (weeks, discord_id))
        conn.commit()

def set_inactivity_warnings(discord_id: int, warnings: int):
    ensure_user(discord_id)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('UPDATE users SET inactivity_warnings = ? WHERE discord_id = ?', (warnings, discord_id))
        conn.commit()

def start_shift(discord_id: int, shift_type: str = 'Hamburg Police Department') -> bool:
    ensure_user(discord_id)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT id FROM shifts WHERE discord_id = ? AND end_time = 0', (discord_id,))
        if cursor.fetchone():
            return False
        cursor.execute(
            'INSERT INTO shifts (discord_id, start_time, paused_at, paused_total, shift_type) VALUES (?, ?, 0, 0, ?)',
            (discord_id, int(time.time()), shift_type)
        )
        conn.commit()
        return True

def get_current_shift(discord_id: int) -> dict | None:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            'SELECT id, start_time, paused_at, paused_total, shift_type FROM shifts WHERE discord_id = ? AND end_time = 0',
            (discord_id,)
        )
        row = cursor.fetchone()
        if not row:
            return None
        return {
            'id': row[0],
            'start_time': row[1],
            'paused_at': row[2],
            'paused_total': row[3],
            'shift_type': row[4]
        }

def get_last_shift(discord_id: int, shift_type: str = None) -> dict | None:
    with get_connection() as conn:
        cursor = conn.cursor()
        if shift_type:
            cursor.execute(
                'SELECT id, start_time, end_time, duration FROM shifts WHERE discord_id = ? AND end_time > 0 AND shift_type = ? ORDER BY end_time DESC LIMIT 1',
                (discord_id, shift_type)
            )
        else:
            cursor.execute(
                'SELECT id, start_time, end_time, duration FROM shifts WHERE discord_id = ? AND end_time > 0 ORDER BY end_time DESC LIMIT 1',
                (discord_id,)
            )
        row = cursor.fetchone()
        if not row:
            return None
        return {
            'id': row[0],
            'start_time': row[1],
            'end_time': row[2],
            'duration': row[3]
        }

def pause_shift(discord_id: int) -> bool:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            'SELECT id, paused_at FROM shifts WHERE discord_id = ? AND end_time = 0',
            (discord_id,)
        )
        row = cursor.fetchone()
        if not row or row[1] > 0:
            return False
        cursor.execute(
            'UPDATE shifts SET paused_at = ? WHERE id = ?',
            (int(time.time()), row[0])
        )
        conn.commit()
        return True

def resume_shift(discord_id: int) -> bool:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            'SELECT id, paused_at, paused_total FROM shifts WHERE discord_id = ? AND end_time = 0',
            (discord_id,)
        )
        row = cursor.fetchone()
        if not row or row[1] == 0:
            return False
        shift_id, paused_at, paused_total = row
        additional_pause = int(time.time()) - paused_at
        cursor.execute(
            'UPDATE shifts SET paused_at = 0, paused_total = ? WHERE id = ?',
            (paused_total + additional_pause, shift_id)
        )
        conn.commit()
        return True

def end_shift(discord_id: int) -> tuple[bool, int]:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            'SELECT id, start_time, paused_at, paused_total FROM shifts WHERE discord_id = ? AND end_time = 0',
            (discord_id,)
        )
        row = cursor.fetchone()
        if not row:
            return False, 0

        shift_id, start_time, paused_at, paused_total = row
        end_time = int(time.time())

        if paused_at > 0:
            paused_total += end_time - paused_at

        duration = max(0, end_time - start_time - paused_total)
        cursor.execute(
            'UPDATE shifts SET end_time = ?, duration = ?, paused_at = 0, paused_total = ? WHERE id = ?',
            (end_time, duration, paused_total, shift_id)
        )
        conn.commit()
        return True, duration

def get_current_shift_start(discord_id: int):
    shift = get_current_shift(discord_id)
    return shift['start_time'] if shift else None

def get_total_shift_duration(discord_id: int, shift_type: str = None) -> int:
    with get_connection() as conn:
        cursor = conn.cursor()
        if shift_type:
            cursor.execute('SELECT SUM(duration) FROM shifts WHERE discord_id = ? AND end_time > 0 AND shift_type = ?', (discord_id, shift_type))
        else:
            cursor.execute('SELECT SUM(duration) FROM shifts WHERE discord_id = ? AND end_time > 0', (discord_id,))
        row = cursor.fetchone()
        return row[0] if row and row[0] else 0

def get_shift_count(discord_id: int, shift_type: str = None) -> int:
    with get_connection() as conn:
        cursor = conn.cursor()
        if shift_type:
            cursor.execute('SELECT COUNT(*) FROM shifts WHERE discord_id = ? AND end_time > 0 AND shift_type = ?', (discord_id, shift_type))
        else:
            cursor.execute('SELECT COUNT(*) FROM shifts WHERE discord_id = ? AND end_time > 0', (discord_id,))
        row = cursor.fetchone()
        return row[0] if row else 0

def get_all_active_shifts() -> list:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            'SELECT discord_id, start_time, paused_at, paused_total, shift_type FROM shifts WHERE end_time = 0'
        )
        return cursor.fetchall()

def get_shift_leaderboard(shift_type: str = None) -> list:
    with get_connection() as conn:
        cursor = conn.cursor()
        if shift_type:
            cursor.execute('''
                SELECT discord_id, SUM(duration) as total_time, COUNT(*) as shift_count
                FROM shifts
                WHERE end_time > 0 AND shift_type = ?
                GROUP BY discord_id
                ORDER BY total_time DESC
            ''', (shift_type,))
        else:
            cursor.execute('''
                SELECT discord_id, SUM(duration) as total_time, COUNT(*) as shift_count
                FROM shifts
                WHERE end_time > 0
                GROUP BY discord_id
                ORDER BY total_time DESC
            ''')
        return cursor.fetchall()

def clear_all_shifts():
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('DELETE FROM shifts')
        conn.commit()

def get_all_users_stats():
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT u.discord_id,
                   IFNULL(SUM(s.duration), 0) as total_duration,
                   u.streak,
                   u.loa_until,
                   u.consecutive_active_weeks,
                   u.inactivity_warnings
            FROM users u
            LEFT JOIN shifts s ON u.discord_id = s.discord_id AND s.end_time > 0
            GROUP BY u.discord_id
        ''')
        return cursor.fetchall()

def create_loa_request(discord_id: int, reason: str, duration_days: int, loa_until: int, message_id: int):
    ensure_user(discord_id)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            'INSERT INTO loa_requests (discord_id, reason, duration_days, loa_until, status, request_message_id, requested_at) VALUES (?, ?, ?, ?, ?, ?, ?)',
            (discord_id, reason, duration_days, loa_until, 'pending', message_id, int(time.time()))
        )
        conn.commit()

def get_loa_request_by_message(message_id: int):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            'SELECT id, discord_id, reason, duration_days, loa_until, status FROM loa_requests WHERE request_message_id = ?',
            (message_id,)
        )
        return cursor.fetchone()

def get_loa_request_requested_at(request_id: int) -> int:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT requested_at FROM loa_requests WHERE id = ?', (request_id,))
        row = cursor.fetchone()
        return row[0] if row else int(time.time())

def update_loa_request_status(request_id: int, status: str):
    with get_connection() as conn:
        cursor = conn.cursor()
        if status == 'approved':
            cursor.execute('UPDATE loa_requests SET status = ?, approved_at = ? WHERE id = ?', (status, int(time.time()), request_id))
        else:
            cursor.execute('UPDATE loa_requests SET status = ? WHERE id = ?', (status, request_id))
        conn.commit()

def update_loa_until(request_id: int, new_loa_until: int):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('UPDATE loa_requests SET loa_until = ? WHERE id = ?', (new_loa_until, request_id))
        conn.commit()


def get_active_loa(discord_id: int) -> dict | None:
    now = int(time.time())
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            'SELECT id, reason, duration_days, loa_until FROM loa_requests WHERE discord_id = ? AND status = ? AND loa_until > ? ORDER BY requested_at DESC LIMIT 1',
            (discord_id, 'approved', now)
        )
        row = cursor.fetchone()
        if not row:
            return None
        return {'id': row[0], 'reason': row[1], 'duration_days': row[2], 'loa_until': row[3]}

def get_loa_history(discord_id: int) -> list:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            'SELECT id, reason, duration_days, loa_until, status, requested_at FROM loa_requests WHERE discord_id = ? ORDER BY requested_at DESC',
            (discord_id,)
        )
        return cursor.fetchall()

def get_expired_loas() -> list:
    now = int(time.time())
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            'SELECT id, discord_id, loa_until FROM loa_requests WHERE status = ? AND loa_until <= ?',
            ('approved', now)
        )
        return [{'id': row[0], 'discord_id': row[1], 'loa_until': row[2]} for row in cursor.fetchall()]

def get_user_shifts(discord_id: int) -> list:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            'SELECT id, start_time, end_time, duration, paused_total, shift_type FROM shifts WHERE discord_id = ? ORDER BY start_time DESC',
            (discord_id,)
        )
        return cursor.fetchall()

def update_shift_duration(shift_id: int, duration: int):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('UPDATE shifts SET duration = ? WHERE id = ?', (duration, shift_id))
        conn.commit()

def delete_shift(shift_id: int):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('DELETE FROM shifts WHERE id = ?', (shift_id,))
        conn.commit()

def clear_user_shifts(discord_id: int):
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('DELETE FROM shifts WHERE discord_id = ?', (discord_id,))
        conn.commit()

def create_approved_loa_request(discord_id: int, reason: str, duration_days: int, loa_until: int):
    ensure_user(discord_id)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            'INSERT INTO loa_requests (discord_id, reason, duration_days, loa_until, status, request_message_id, requested_at, approved_at) VALUES (?, ?, ?, ?, ?, 0, ?, ?)',
            (discord_id, reason, duration_days, loa_until, 'approved', int(time.time()), int(time.time()))
        )
        conn.commit()

def get_user_settings(discord_id: int):
    ensure_user(discord_id)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT notify_inactive_dm, hide_age_group, saved_age_group_role_id FROM users WHERE discord_id = ?', (discord_id,))
        row = cursor.fetchone()
        if row:
            return row
        return (0, 0, None)

def update_user_settings(discord_id: int, notify_inactive_dm: int, hide_age_group: int, saved_age_group_role_id: int):
    ensure_user(discord_id)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            'UPDATE users SET notify_inactive_dm = ?, hide_age_group = ?, saved_age_group_role_id = ? WHERE discord_id = ?',
            (notify_inactive_dm, hide_age_group, saved_age_group_role_id, discord_id)
        )
        conn.commit()

def get_batch_activity_data(shift_type: str) -> tuple[dict, dict]:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT discord_id, loa_until FROM users')
        users_loa = {row[0]: row[1] for row in cursor.fetchall()}
        cursor.execute('SELECT discord_id, SUM(duration) FROM shifts WHERE end_time > 0 AND shift_type = ? GROUP BY discord_id', (shift_type,))
        shift_durations = {row[0]: row[1] for row in cursor.fetchall()}
        return users_loa, shift_durations

def get_oldest_shift_start_time() -> int | None:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT MIN(start_time) FROM shifts WHERE end_time > 0')
        row = cursor.fetchone()
        return row[0] if row and row[0] is not None else None

def get_ended_loas_in_period(start_time: int, end_time: int) -> dict[int, int]:
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT discord_id, MAX(loa_until) FROM loa_requests
            WHERE status IN ('approved', 'ended')
              AND loa_until >= ?
              AND loa_until <= ?
            GROUP BY discord_id
        ''', (start_time, end_time))
        return {row[0]: row[1] for row in cursor.fetchall()}

def set_age_verification_done(discord_id: int, done: int):
    ensure_user(discord_id)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('UPDATE users SET age_verification_done = ? WHERE discord_id = ?', (done, discord_id))
        conn.commit()

def is_age_verified(discord_id: int) -> bool:
    ensure_user(discord_id)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('SELECT age_verification_done FROM users WHERE discord_id = ?', (discord_id,))
        row = cursor.fetchone()
        return bool(row[0]) if row else False
