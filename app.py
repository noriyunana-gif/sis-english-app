import streamlit as st
import json
import random
import os
import re
import uuid
from datetime import datetime, timedelta
import pandas as pd
import streamlit.components.v1 as components
import gspread
from google.oauth2.service_account import Credentials

# ==========================================
# 0. 外部APIクライアントのダミー初期化（エラー回避用）
# ==========================================
# Anthropic API等を使用する場合は、ここで初期化してください。
# 例: import anthropic; client_ai = anthropic.Anthropic(api_key="...")
client_ai = None

# ==========================================
# 1. 初期設定 & UIデザイン
# ==========================================
st.set_page_config(page_title="Starry English Pro", layout="wide", page_icon="✨")

st.markdown("""
<style>
.stApp { background-color: #0b0e14; color: #ffffff; }
/* ▼ 1. 問題が表示されるカードの背景（白に近いグレー） */
.word-card {
    background-color: #f8fafc !important; /* 背景を白にする */
    border: 2px solid #cbd5e1 !important;
    padding: 30px 20px !important;
    border-radius: 15px !important;
}

/* ▼ 2. 問題の文字（濃い紺色） */
.word-display {
    color: #0f172a !important; /* 文字をほぼ黒に近い紺色にする */
    font-size: clamp(32px, 10vw, 64px) !important;
    font-weight: 800 !important;
}

.progress-box { background-color: rgba(0, 242, 254, 0.05); padding: 15px; border-radius: 10px; border: 1px solid #00f2fe; margin-bottom: 20px; text-align: center; }
.status-board { background: linear-gradient(145deg, #1f2937, #111827); padding: 20px; border-radius: 15px; text-align: center; margin-bottom: 15px; border: 1px solid #4b5563; box-shadow: 0 4px 15px rgba(0,0,0,0.3); }

/* ▼ 修正: 文字色を #9ca3af から #d1d5db (少し明るいグレー) にして視認性UP */
.status-title { color: #d1d5db; font-size: 14px; font-weight: bold; margin-bottom: 5px; }
.status-value-fire { font-size: 48px; font-weight: 900; color: #fb923c; margin: 0; line-height: 1; }
.status-value-star { font-size: 48px; font-weight: 900; color: #facc15; margin: 0; line-height: 1; }

div.row-widget.stRadio > div { flex-direction: column; }

/* ▼ 修正: テストの選択肢を見やすく、タップしやすく */
/* ▼ 四択のボタン全体のスタイル */
div.stRadio > div[role="radiogroup"] > label {
   background-color: #ffffff !important; /* ボタンの背景を真っ白に */
   padding: 16px 20px !important; 
   border-radius: 12px !important; 
   border: 3px solid #00f2fe !important; /* 枠線を太い水色にして目立たせる */
   margin-bottom: 12px !important; 
   box-shadow: 0 4px 10px rgba(0,0,0,0.3) !important;
}

/* ▼ ボタンの中の文字（ここが超重要！） */
div.stRadio > div[role="radiogroup"] > label p {
   color: #000000 !important; /* 文字の色を真っ黒に固定 */
   font-size: 18px !important; /* スマホで見やすいように少し大きく */
   font-weight: bold !important; /* 太字にしてクッキリ */
}

/* ボタンも少し枠線を太くして視認性を上げる */
div.stButton > button { background-color: #1f2937 !important; color: #ffffff !important; border: 2px solid #4b5563 !important; border-radius: 10px !important; }
div.stButton > button p { color: #ffffff !important; font-size: 16px !important; }
div.stButton > button:hover, div.stButton > button:active { background-color: #374151 !important; border-color: #00f2fe !important; color: #00f2fe !important; }
div.stButton > button:hover p, div.stButton > button:active p { color: #00f2fe !important; }
div.stButton > button[kind="primary"] { background-color: #00f2fe !important; border-color: #00f2fe !important; }
div.stButton > button[kind="primary"] p { color: #0b0e14 !important; font-weight: bold !important; }
</style>
""", unsafe_allow_html=True)

def get_logical_today_date():
    now_jst = datetime.utcnow() + timedelta(hours=9)
    if now_jst.hour < 7:
        return (now_jst - timedelta(days=1)).date()
    return now_jst.date()

today_date = get_logical_today_date()
today_str = str(today_date)

def clean_meaning(text):
    return re.sub(r'^[^:：]+[:：]\s*', '', text).strip()

def render_audio_button(text):
    btn_id = str(uuid.uuid4()).replace("-", "")
    escaped_text = text.replace("'", "\\'").replace('"', '\\"').replace('\n', ' ')
    html_code = f"""
    <style>
    body {{ margin: 0; padding: 0; background-color: #0b0e14; overflow: hidden; }}
    .btn {{
        background-color: #1f2937; color: #ffffff; border: 1px solid #374151; border-radius: 10px;
        font-size: 16px; width: 100%; height: 42px; cursor: pointer; transition: all 0.2s ease; font-family: sans-serif;
    }}
    .btn:hover, .btn:active {{ background-color: #374151; border-color: #00f2fe; color: #00f2fe; }}
    </style>
    <button class="btn" onclick="speak_{btn_id}()">🔊 音声</button>
    <script>
        function speak_{btn_id}() {{
            window.speechSynthesis.cancel();
            var msg = new SpeechSynthesisUtterance("{escaped_text}");
            msg.lang = 'en-US'; msg.rate = 0.9;
            window.speechSynthesis.speak(msg);
        }}
    </script>
    """
    components.html(html_code, height=45)

# ==========================================
# 2. データ正規化 & クラウド同期
# ==========================================
JSON_PATH = 'English-study/words.json'
HISTORY_PATH = 'English-study/history.json'
REVIEW_STATE_PATH = 'English-study/review_state.json'
os.makedirs('English-study', exist_ok=True)
SHEET_ID = "1Q5_BicsT7YScEkLF_LiX026uPVSE4i950PzFUgv5IhU"

@st.cache_resource
def get_gs_client():
    if "GOOGLE_CREDENTIALS" not in st.secrets:
        return None # シークレットがない場合はNoneを返す
    creds_json = json.loads(st.secrets["GOOGLE_CREDENTIALS"])
    scopes = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
    creds = Credentials.from_service_account_info(creds_json, scopes=scopes)
    return gspread.authorize(creds)

def normalize_word_data(w):
    meaning = str(w.get("meaning") or "").strip()
    if not meaning and "meanings" in w and isinstance(w["meanings"], dict):
        meaning = " / ".join(str(v) for v in w["meanings"].values())
       
    ai_note = str(w.get("ai_note") or "").strip()
    if not ai_note: ai_note = str(w.get("aiNote") or "").strip()

    return {
        "word": str(w.get("word") or "").strip(),
        "meaning": meaning,
        "level": int(w.get("level") or 0),
        "wrong_count": int(w.get("wrong_count") or 0),
        "total_wrong_count": int(w.get("total_wrong_count") or w.get("wrong_count") or 0),
        "next_review": str(w.get("next_review") or "").strip(),
        "last_studied": str(w.get("last_studied") or "").strip(),
        "last_tested_date": str(w.get("last_tested_date") or "").strip(),
        "ai_note": ai_note,
        "user_mnemonic": str(w.get("user_mnemonic") or "").strip()
    }

if 'cloud_data_loaded' not in st.session_state:
    with st.spinner("☁️ クラウドデータをチェック中..."):
        client_gs = get_gs_client()
        if client_gs is None:
            st.warning("⚠️ Google連携の設定が見つかりません。ローカル環境のみで動作します。")
            st.session_state.cloud_data_loaded = True
        else:
            try:
                spreadsheet = client_gs.open_by_key(SHEET_ID)
                ws_words = spreadsheet.worksheet("Words")
                cloud_records = ws_words.get_all_records()
                is_corrupted = len(cloud_records) > 0 and all(str(w.get('meaning', '')).strip() == '' for w in cloud_records)
               
                local_data_length = 0
                if os.path.exists(JSON_PATH):
                    try:
                        with open(JSON_PATH, 'r', encoding='utf-8') as f:
                            local_data_length = len(json.load(f))
                    except: pass

                if is_corrupted:
                    st.warning("⚠️ スプレッドシートのデータ破損を検知しました。ローカルJSONを優先します。")
                elif local_data_length == 0 or len(cloud_records) > local_data_length:
                    for w in cloud_records:
                        if w.get('level') == '': w['level'] = 0
                        if w.get('wrong_count') == '': w['wrong_count'] = 0
                    with open(JSON_PATH, 'w', encoding='utf-8') as f:
                        json.dump(cloud_records, f, ensure_ascii=False, indent=4)
                       
                try:
                    ws_history = spreadsheet.worksheet("History")
                    hist_records = ws_history.get_all_records()
                    hist_dict = {}
                    for r in hist_records:
                        date_key = str(r.get("date", "")).strip()
                        if date_key:
                            hist_dict[date_key] = {
                                "test_count": int(r.get("test_count", r.get("count", 0)) or 0),
                                "learned_count": int(r.get("learned_count", 0) or 0),
                                "correct_test_count": int(r.get("correct_test_count", 0) or 0),
                                "applied_count": int(r.get("applied_count", 0) or 0)
                            }
                    with open(HISTORY_PATH, 'w', encoding='utf-8') as f:
                        json.dump(hist_dict, f, ensure_ascii=False, indent=4)
                except: pass
               
                try:
                    ws_goals = spreadsheet.worksheet("Goals")
                    goals_records = ws_goals.get_all_records()
                    if goals_records: st.session_state.target_q = int(goals_records[0].get("TargetQuestions", 50))
                except: st.session_state.target_q = 50
               
                st.session_state.cloud_data_loaded = True
            except Exception as e:
                st.error(f"データ復元エラー: {e}")

def load_data():
    if not os.path.exists(JSON_PATH) or os.path.getsize(JSON_PATH) == 0: return []
    try:
        with open(JSON_PATH, 'r', encoding='utf-8') as f: raw_data = json.load(f)
        seen = set(); unique_data = []
        for w in raw_data:
            word_text = str(w.get("word") or "").strip()
            if not word_text: continue
            if word_text.lower() not in seen:
                seen.add(word_text.lower())
                unique_data.append(normalize_word_data(w))
        return unique_data
    except: return []

def save_data(data):
    with open(JSON_PATH, 'w', encoding='utf-8') as f: json.dump(data, f, ensure_ascii=False, indent=4)

def load_history():
    if not os.path.exists(HISTORY_PATH) or os.path.getsize(HISTORY_PATH) == 0: return {}
    try:
        with open(HISTORY_PATH, 'r', encoding='utf-8') as f:
            data = json.load(f)
            for k, v in data.items():
                if isinstance(v, int): data[k] = {"test_count": v, "learned_count": 0, "correct_test_count": 0, "applied_count": 0}
            return data
    except: return {}

def add_history_count(date_str, action_type="test"):
    history = load_history()
    if date_str not in history:
        history[date_str] = {"test_count": 0, "learned_count": 0, "correct_test_count": 0, "applied_count": 0}
   
    if "correct_test_count" not in history[date_str]: history[date_str]["correct_test_count"] = 0
    if "applied_count" not in history[date_str]: history[date_str]["applied_count"] = 0
       
    if action_type == "test_correct":
        history[date_str]["test_count"] += 1
        history[date_str]["correct_test_count"] += 1
    elif action_type == "test_wrong":
        history[date_str]["test_count"] += 1
    elif action_type == "learn":
        history[date_str]["learned_count"] += 1
    elif action_type == "applied":
        history[date_str]["applied_count"] += 1
       
    with open(HISTORY_PATH, 'w', encoding='utf-8') as f: json.dump(history, f, ensure_ascii=False, indent=4)

def sync_to_sheet(show_spinner=True):
    def _sync():
        client_gs = get_gs_client()
        if client_gs is None: return # シークレット未設定時はスキップ
        try:
            spreadsheet = client_gs.open_by_key(SHEET_ID)
            ws_words = spreadsheet.worksheet("Words")
            data = load_data()
            sheet_data = [["word", "meaning", "level", "next_review", "wrong_count", "total_wrong_count", "ai_note", "last_studied", "last_tested_date", "user_mnemonic"]]
            for w in data:
                sheet_data.append([
                    w.get("word", ""), w.get("meaning", ""), int(w.get("level", 0) or 0),
                    str(w.get("next_review", "")), int(w.get("wrong_count", 0) or 0), int(w.get("total_wrong_count", 0) or 0),
                    w.get("ai_note", ""), str(w.get("last_studied", "")), str(w.get("last_tested_date", "")),
                    w.get("user_mnemonic", "")
                ])
            ws_words.clear()
            ws_words.update(sheet_data)
           
            try:
                ws_history = spreadsheet.worksheet("History")
                history_data = load_history()
                hist_sheet_data = [["date", "test_count", "learned_count", "correct_test_count", "applied_count"]]
                for d, counts in history_data.items():
                    hist_sheet_data.append([
                        d, counts.get("test_count", 0), counts.get("learned_count", 0),
                        counts.get("correct_test_count", 0), counts.get("applied_count", 0)
                    ])
                ws_history.clear()
                ws_history.update(hist_sheet_data)
            except: pass
        except Exception as e:
            if show_spinner: st.error(f"同期エラー: {e}")

    if show_spinner:
        with st.spinner("☁️ スプレッドシートへ進行状況をセーブ中..."):
            _sync()
            st.success("✅ クラウドへのセーブが完了しました！")
    else: _sync()

# ==========================================
# 3. 学習ロジック & AI連携
# ==========================================

def update_word(word_text, action, is_correct=True, mark_as_weak=False):
    data = load_data()
    for w in data:
        if w.get('word') == word_text:
            curr_lvl = int(w.get('level') or 0)
            curr_w = int(w.get('wrong_count') or 0)

            if action == "study":
                w['level'] = 1 if curr_lvl == 0 else curr_lvl
                w['last_studied'] = today_str
                w['next_review'] = today_str
                if mark_as_weak:
                    w['wrong_count'] = curr_w + 1
                    w['total_wrong_count'] = int(w.get('total_wrong_count', 0)) + 1
                add_history_count(today_str, "learn")
                   
            elif action == "test":
                w['last_tested_date'] = today_str
                if is_correct:
                    w['wrong_count'] = 0
                    new_lvl = curr_lvl + 1
                    intervals = [0, 0, 1, 3, 7, 15, 30, 90]
                    w['level'] = new_lvl
                    w['next_review'] = str(today_date + timedelta(days=intervals[min(new_lvl, 7)]))
                else:
                    w['level'] = max(1, curr_lvl - 1)
                    w['wrong_count'] = curr_w + 1
                    w['total_wrong_count'] = int(w.get('total_wrong_count', 0)) + 1
                    w['next_review'] = str(today_date + timedelta(days=1))
                add_history_count(today_str, "test_correct" if is_correct else "test_wrong")
               
            elif action == "review_test":
                if not is_correct:
                    w['wrong_count'] = curr_w + 1
                    w['total_wrong_count'] = int(w.get('total_wrong_count', 0)) + 1
                add_history_count(today_str, "test_correct" if is_correct else "test_wrong")
                   
            elif action == "weak_test":
                if is_correct:
                    w['wrong_count'] = 0
                    if curr_lvl == 0: w['level'] = 1
                else:
                    w['wrong_count'] = curr_w + 1
                    w['total_wrong_count'] = int(w.get('total_wrong_count', 0)) + 1
                add_history_count(today_str, "test_correct" if is_correct else "test_wrong")
            break
           
    save_data(data)
   
    if 'action_count' not in st.session_state: st.session_state.action_count = 0
    st.session_state.action_count += 1
    if st.session_state.action_count >= 5:
        sync_to_sheet(show_spinner=False)
        st.session_state.action_count = 0

# ==========================================
# 4. データ分類 & ゲーミフィケーション計算
# ==========================================
all_words = load_data()
valid_words = [w for w in all_words if str(w.get('meaning') or '').strip() != '']

study_pool = []
test_pool = []
weak_pool = []
master_pool = []

for w in valid_words:
    lvl = int(w.get('level') or 0)
    wrong = int(w.get('wrong_count') or 0)
    last_studied = str(w.get('last_studied') or "").strip()
    last_tested = str(w.get('last_tested_date') or "").strip()
    next_rev = str(w.get('next_review') or "").strip()
   
    if lvl == 0 and last_studied != today_str: study_pool.append(w)
    if 0 < lvl < 5 and last_tested != today_str:
        if next_rev == "" or next_rev <= today_str: test_pool.append(w)
    if wrong > 0 and lvl < 5: weak_pool.append(w)
    if lvl >= 5: master_pool.append(w)

def get_streak():
    history = load_history()
    streak = 0
    check_date = today_date
    if str(check_date) not in history and str(check_date - timedelta(days=1)) in history:
        check_date = check_date - timedelta(days=1)
    while str(check_date) in history and history[str(check_date)].get("test_count", 0) > 0:
        streak += 1; check_date -= timedelta(days=1)
    return streak

total_xp = sum([int(w.get('level') or 0) for w in valid_words]) * 10
user_level = (total_xp // 100) + 1
if user_level < 5: rank_title = "🌱 見習い学習者"
elif user_level < 15: rank_title = "⚔️ 駆け出し戦士"
elif user_level < 30: rank_title = "🛡️ エリート学習者"
else: rank_title = "👑 英単語マスター"

# ==========================================
# 5. サイドバー (司令室)
# ==========================================
with st.sidebar:
    st.title("🛰️ 司令室")
   
    st.markdown(f"""
    <div class="status-board">
        <div class="status-title">🔥 連続学習ストリーク</div>
        <p class="status-value-fire">{get_streak()}<span style="font-size: 20px; color: white;"> 日</span></p>
    </div>
    <div class="status-board">
        <div class="status-title">{rank_title}</div>
        <p class="status-value-star">{user_level}<span style="font-size: 20px; color: white;"> Lv</span></p>
        <div style="color:#9ca3af; font-size:12px; margin-top:5px;">次のレベルまであと {100 - (total_xp % 100)} XP</div>
        <progress value="{total_xp % 100}" max="100" style="width:100%; height:10px; margin-top:5px;"></progress>
    </div>
    """, unsafe_allow_html=True)
   
    st.markdown("---")
   
    new_target = st.number_input("🎯 今日の目標問題数", min_value=10, max_value=1000, value=st.session_state.get('target_q', 50), step=10)
    if new_target != st.session_state.get('target_q', 50):
        st.session_state.target_q = new_target
        try:
            client_gs = get_gs_client()
            if client_gs:
                ws_goals = client_gs.open_by_key(SHEET_ID).worksheet("Goals")
                ws_goals.update_acell("B2", new_target)
                st.toast(f"🎯 目標を {new_target} 問に保存しました！")
        except Exception as e: st.error("クラウドへの目標保存に失敗しました。")

    target_q = st.session_state.get('terget_q',50)
    history_data = load_history()
    today_progress = history_data.get(today_str, {"test_count": 0, "learned_count": 0})
    tested_today = today_progress.get("test_count", 0)
    learned_today = today_progress.get("learned_count", 0)
   
    st.markdown(f'''
    <div class="progress-box">
        <p style="margin:0; color:#9ca3af; font-size:14px;">📝 今日のテスト数</p>
        <h2 style="margin:0; color:#00f2fe;">{tested_today} <span style="font-size:16px;">/ {target_q} 問</span></h2>
        <progress value="{min(tested_today, target_q)}" max="{target_q}" style="width:100%; height:8px; margin-top:5px;"></progress>
        <p style="margin-top:10px; margin-bottom:0; color:#9ca3af; font-size:14px;">📖 今日新しく学んだ単語</p>
        <h3 style="margin:0; color:#10b981;">{learned_today} <span style="font-size:14px;">words</span></h3>
    </div>
    ''', unsafe_allow_html=True)

    st.markdown("---")
    if st.button("📥 クラウドからロード (端末切替時)", use_container_width=True):
        with st.spinner("クラウドからデータを取得中..."):
            client_gs = get_gs_client()
            if client_gs:
                ws_words = client_gs.open_by_key(SHEET_ID).worksheet("Words")
                cloud_records = ws_words.get_all_records()
                for w in cloud_records:
                    if w.get('level') == '': w['level'] = 0
                    if w.get('wrong_count') == '': w['wrong_count'] = 0
                with open(JSON_PATH, 'w', encoding='utf-8') as f:
                    json.dump(cloud_records, f, ensure_ascii=False, indent=4)
                st.toast("✅ クラウドから最新データを読み込みました！")
                st.rerun()
            else:
                st.error("Google連携設定がありません。")

    with st.expander("⚙️ 設定 / リセット"):
        st.warning("⚠️ 全ての学習進捗を初期化します。")
        if st.button("🔴 最初からやり直す", use_container_width=True):
            data = load_data()
            for w in data:
                w['level'] = 0; w['wrong_count'] = 0; w['total_wrong_count'] = 0
                w['last_studied'] = ""; w['next_review'] = ""; w['last_tested_date'] = ""
            save_data(data)
            with open(HISTORY_PATH, 'w', encoding='utf-8') as f: json.dump({}, f)
            if os.path.exists(REVIEW_STATE_PATH): os.remove(REVIEW_STATE_PATH)
            for key in list(st.session_state.keys()): del st.session_state[key]
            st.rerun()

# ==========================================
# 6. メインタブ
# ==========================================
if 'options' not in st.session_state: st.session_state.options = []
if 'answered' not in st.session_state: st.session_state.answered = False

tabs = st.tabs(["📖 学習", "📝 テスト", "🔄 総復習", "🔥 苦手", "🎓 マスター", "📊 進捗", "📅 記録", "🛠️ 管理"])

# --- [学習タブ] ---
with tabs[0]:
    if study_pool:
        if 'c_study' not in st.session_state: st.session_state.c_study = random.choice(study_pool)
        q = st.session_state.c_study
        st.markdown(f'<div class="word-card"><div class="word-display">{q.get("word", "")}</div></div>', unsafe_allow_html=True)

        c1, c2 = st.columns(2)
        with c1: render_audio_button(q.get('word', ''))
        with c2:
            if st.button("🚩 苦手に追加", use_container_width=True, key="s_weak"):
                update_word(q.get('word', ''), "study", mark_as_weak=True)
                del st.session_state.c_study; st.toast('🚨 苦手リストに追加しました'); st.rerun()

        with st.expander(f"意味を見る（{q.get('word', '')}）"):
            st.info(f"意味: {q.get('meaning', '不明')}")
            if q.get('user_mnemonic'): st.success(f"📝 マイメモ: {q.get('user_mnemonic')}")
            if q.get('ai_note'): st.write(f"💡 語源メモ: {q.get('ai_note', '')}")
           
            study_memo = st.text_input("📝 オリジナルの語呂合わせを思いついたらメモ！", value=q.get('user_mnemonic', ''), key=f"study_memo_{q.get('word', '')}")
            if study_memo != q.get('user_mnemonic', ''):
                all_d = load_data()
                for w in all_d:
                    if w.get('word') == q.get('word', ''): w['user_mnemonic'] = study_memo
                save_data(all_d)
                st.session_state.c_study['user_mnemonic'] = study_memo

        if st.button("✅ 学んだ！", use_container_width=True):
            update_word(q.get('word', ''), "study")
            del st.session_state.c_study; st.toast('✨ 新しい単語を学習しました！'); st.rerun()
    else: st.success("🎉 現在、未学習の単語はありません！追加してみましょう。")

# --- [テストタブ] ---
with tabs[1]:
    if test_pool or 'c_test' in st.session_state:
        st.markdown(f'<div style="font-size: 16px; color: #d1d5db; margin-bottom: 10px;">📝 残り問題数: {len(test_pool)} 問</div>', unsafe_allow_html=True)
        if 'c_test' not in st.session_state: st.session_state.c_test = random.choice(test_pool)
        qt = st.session_state.c_test
        st.markdown(f'<div class="word-card"><div class="word-display">{qt.get("word", "")}</div></div>', unsafe_allow_html=True)

        if not st.session_state.options:
            cor = clean_meaning(qt.get('meaning', ''))
            others = list(set([clean_meaning(w.get('meaning', '')) for w in valid_words if w.get('word', '') != qt.get('word', '')]))
            st.session_state.options = random.sample(others, min(3, len(others))) + [cor] if len(others) >= 3 else others + [cor]
            random.shuffle(st.session_state.options)
            st.session_state.correct_m = cor

        if not st.session_state.answered:
            ans = st.radio("正しい意味は？", st.session_state.options, key=f"r_{qt.get('word', '')}")
            ca, cb = st.columns(2)
            if ca.button("回答確定", use_container_width=True):
                st.session_state.answered = True
                st.session_state.is_correct_now = (ans == st.session_state.correct_m)
                update_word(qt.get('word', ''), "test", st.session_state.is_correct_now)
                if st.session_state.is_correct_now: st.toast('🎉 正解！ +10 XP', icon='🌟')
                st.rerun()
            if cb.button("❓ わからない", use_container_width=True):
                st.session_state.answered = True
                st.session_state.is_correct_now = False
                update_word(qt.get('word', ''), "test", False)
                st.rerun()
        else:
            if st.session_state.is_correct_now:
                st.success("正解！ ✨ 復習間隔が延びました。")
                render_audio_button(qt.get('word', ''))
                st.caption(f"📊 現在のレベル: {qt.get('level', 0)} | 連続ミス: {qt.get('wrong_count', 0)}回 | 累計ミス: {qt.get('total_wrong_count', 0)}回")
                if qt.get('user_mnemonic'): st.success(f"📝 あなたのメモ: {qt.get('user_mnemonic')}")
                if st.button("次の問題へ👉", use_container_width=True):
                    del st.session_state.c_test; st.session_state.answered = False; st.session_state.options = []; st.rerun()
            else:
                st.error("不正解... レベルが1つ下がりました。「🔥 苦手リスト」にストックされます！")
                st.info(f"💡 正解: **{qt.get('meaning', '')}**")
                render_audio_button(qt.get('word', ''))
                st.caption(f"📊 現在のレベル: {qt.get('level', 0)} | 連続ミス: {qt.get('wrong_count', 0)}回 | 累計ミス: {qt.get('total_wrong_count', 0)}回")
                st.markdown("---")
                user_memo_input = st.text_input("📝 語呂合わせや独自の覚え方を記録しよう！", value=qt.get('user_mnemonic', ''), key=f"test_memo_{qt.get('word', '')}")
                if st.button("💾 メモを保存して次の問題へ 👉", use_container_width=True, type="primary"):
                    all_d = load_data()
                    for w in all_d:
                        if w.get('word') == qt.get('word', ''): w['user_mnemonic'] = user_memo_input
                    save_data(all_d)
                    del st.session_state.c_test; st.session_state.answered = False; st.session_state.options = [];
                    st.rerun()
    else: st.success("🎯 今日のテストはすべて完了しました！お疲れ様です！")

# --- [総復習タブ] ---
with tabs[2]:
    st.markdown('<div style="font-size: 18px; color: #10b981; font-weight: bold; margin-bottom: 10px;">🔄 総復習モード（エビングハウスの影響なし）</div>', unsafe_allow_html=True)
    learned_words = [w for w in valid_words if int(w.get('level') or 0) > 0]
   
    if not learned_words:
        st.info("まだ学習した単語がありません。「📖 学習」タブで単語を学んでから来てください！")
    else:
        c1, c2 = st.columns([2, 1])
        with c1:
            sort_mode = st.selectbox("🔄 出題の順番", ["ランダム", "累計ミス回数が多い順", "レベルが低い順", "レベルが高い順", "追加した順(古い順)", "追加した順(新しい順)"])
        with c2:
            st.write("")
            if st.button("🗑️ 最初からやり直す", use_container_width=True):
                if os.path.exists(REVIEW_STATE_PATH): os.remove(REVIEW_STATE_PATH)
                if 'review_pool' in st.session_state: del st.session_state.review_pool
                if 'c_review' in st.session_state: del st.session_state.c_review
                st.session_state.last_sort_mode = sort_mode
                st.rerun()

        if 'last_sort_mode' not in st.session_state: st.session_state.last_sort_mode = sort_mode
        if st.session_state.last_sort_mode != sort_mode:
            if os.path.exists(REVIEW_STATE_PATH): os.remove(REVIEW_STATE_PATH)
            if 'review_pool' in st.session_state: del st.session_state.review_pool
            if 'c_review' in st.session_state: del st.session_state.c_review
            st.session_state.last_sort_mode = sort_mode
            st.rerun()

        if 'review_pool' not in st.session_state:
            if os.path.exists(REVIEW_STATE_PATH):
                try:
                    with open(REVIEW_STATE_PATH, 'r', encoding='utf-8') as f: st.session_state.review_pool = json.load(f)
                except: pass
            if 'review_pool' not in st.session_state:
                pool = learned_words.copy()
                if sort_mode == "ランダム": random.shuffle(pool)
                elif sort_mode == "累計ミス回数が多い順": pool.sort(key=lambda x: int(x.get('total_wrong_count', 0) or x.get('wrong_count', 0)))
                elif sort_mode == "レベルが低い順": pool.sort(key=lambda x: int(x.get('level', 0)), reverse=True)
                elif sort_mode == "レベルが高い順": pool.sort(key=lambda x: int(x.get('level', 0)))
                elif sort_mode == "追加した順(古い順)": pool.reverse()
                elif sort_mode == "追加した順(新しい順)": pass
                st.session_state.review_pool = pool
                with open(REVIEW_STATE_PATH, 'w', encoding='utf-8') as f: json.dump(st.session_state.review_pool, f, ensure_ascii=False)
                   
        if len(st.session_state.review_pool) == 0 and 'c_review' not in st.session_state:
            st.success("🎉 学習済みの全単語の復習が1周終わりました！素晴らしい！")
            if os.path.exists(REVIEW_STATE_PATH): os.remove(REVIEW_STATE_PATH)
            if st.button("もう1周する 🔄", use_container_width=True, type="primary"): st.rerun()
        else:
            st.markdown(f'<div style="font-size: 16px; color: #9ca3af; margin-bottom: 10px;">📝 残り問題数: <span style="color:#ffffff; font-weight:bold;">{len(st.session_state.review_pool)} 問</span> / 全 {len(learned_words)} 問</div>', unsafe_allow_html=True)
            if 'c_review' not in st.session_state:
                st.session_state.c_review = st.session_state.review_pool.pop()
                with open(REVIEW_STATE_PATH, 'w', encoding='utf-8') as f: json.dump(st.session_state.review_pool, f, ensure_ascii=False)
           
            qr = st.session_state.c_review
            st.markdown(f'<div class="word-card"><div class="word-display">{qr.get("word", "")}</div></div>', unsafe_allow_html=True)

            if 'options_review' not in st.session_state: st.session_state.options_review = []
            if 'answered_review' not in st.session_state: st.session_state.answered_review = False

            if not st.session_state.options_review:
                cor = clean_meaning(qr.get('meaning', ''))
                others = list(set([clean_meaning(w.get('meaning', '')) for w in valid_words if w.get('word', '') != qr.get('word', '')]))
                st.session_state.options_review = random.sample(others, min(3, len(others))) + [cor] if len(others) >= 3 else others + [cor]
                random.shuffle(st.session_state.options_review)
                st.session_state.correct_m_review = cor

            if not st.session_state.answered_review:
                ans_r = st.radio("正しい意味は？", st.session_state.options_review, key=f"rr_{qr.get('word', '')}")
                ca, cb = st.columns(2)
                if ca.button("回答確定", use_container_width=True, key="btn_r_ans"):
                    st.session_state.answered_review = True
                    st.session_state.is_correct_now_review = (ans_r == st.session_state.correct_m_review)
                    update_word(qr.get('word', ''), "review_test", st.session_state.is_correct_now_review)
                    if st.session_state.is_correct_now_review: st.toast('🎉 正解！')
                    st.rerun()
                if cb.button("❓ わからない", use_container_width=True, key="btn_r_dunno"):
                    st.session_state.answered_review = True
                    st.session_state.is_correct_now_review = False
                    update_word(qr.get('word', ''), "review_test", False)
                    st.rerun()
            else:
                if st.session_state.is_correct_now_review:
                    st.success("正解！")
                    render_audio_button(qr.get('word', ''))
                    st.caption(f"📊 現在のレベル: {qr.get('level', 0)} | 連続ミス: {qr.get('wrong_count', 0)}回 | 累計ミス: {qr.get('total_wrong_count', 0)}回")
                    if qr.get('user_mnemonic'): st.success(f"📝 あなたのメモ: {qr.get('user_mnemonic')}")
                    if st.button("次の問題へ👉", use_container_width=True, key="btn_r_next_o"):
                        del st.session_state.c_review; st.session_state.answered_review = False; st.session_state.options_review = []; st.rerun()
                else:
                    st.error("不正解... エビングハウスのレベルは下がりませんが、苦手リストに追加されました！")
                    st.info(f"💡 正解: **{qr.get('meaning', '')}**")
                    render_audio_button(qr.get('word', ''))
                    st.caption(f"📊 現在のレベル: {qr.get('level', 0)} | 連続ミス: {qr.get('wrong_count', 0)}回 | 累計ミス: {qr.get('total_wrong_count', 0)}回")
                   
                    ai_key = f"ai_exp_rev_{qr.get('word', '')}"
                    with st.spinner("AI解説生成中..."):
                        if client_ai and ai_key not in st.session_state:
                            try:
                                prompt = f"英単語「{qr.get('word', '')}」の「語源（接頭辞・語根等）」の簡潔な解説と、その単語を使った短い実践的な英語の例文（日本語訳付き）をセットにして、150～200字以内で出力してください。※事実のみ記載すること。"
                                res = client_ai.messages.create(
                                    model="claude-3-haiku-20240307", max_tokens=250,
                                    messages=[{"role":"user","content":prompt}]
                                )
                                st.session_state[ai_key] = res.content[0].text
                            except Exception as e:
                                st.error(f"AIエラー: {e}")
                   
                    if ai_key in st.session_state: st.markdown(f'<div style="background:#1a202c; padding:15px; border-radius:10px; border-left:5px solid #10b981; margin-bottom:15px;">{st.session_state[ai_key]}</div>', unsafe_allow_html=True)
                    st.markdown("---")
                    user_memo_input = st.text_input("📝 語呂合わせや独自の覚え方を記録しよう！", value=qr.get('user_mnemonic', ''), key=f"rev_memo_{qr.get('word', '')}")
                   
                    if st.button("💾 メモを保存して次の問題へ 👉", use_container_width=True, type="primary", key="btn_r_next_x"):
                        all_d = load_data()
                        for w in all_d:
                            if w.get('word') == qr.get('word', ''): w['user_mnemonic'] = user_memo_input
                        save_data(all_d)
                        del st.session_state.c_review; st.session_state.answered_review = False; st.session_state.options_review = [];
                        if ai_key in st.session_state: del st.session_state[ai_key]
                        st.rerun()

# --- [苦手タブ] ---
with tabs[3]:
    if weak_pool or 'c_weak' in st.session_state or 'c_weak_flash' in st.session_state:
        st.markdown(f'<div style="font-size: 18px; color: #f97316; font-weight: bold; margin-bottom: 10px;">🔥 苦手な単語: {len(weak_pool)} 問</div>', unsafe_allow_html=True)
        weak_mode = st.radio("学習モードを選択", ["📝 テスト形式で解く", "🃏 フラッシュカードで確認"], horizontal=True, label_visibility="collapsed")
        st.markdown("<br>", unsafe_allow_html=True)
       
        if weak_mode == "📝 テスト形式で解く":
            if 'c_weak' not in st.session_state: st.session_state.c_weak = random.choice(weak_pool)
            qw = st.session_state.c_weak
            st.markdown(f'<div class="word-card"><div class="word-display">{qw.get("word", "")}</div></div>', unsafe_allow_html=True)

            if 'options_weak' not in st.session_state: st.session_state.options_weak = []
            if 'answered_weak' not in st.session_state: st.session_state.answered_weak = False

            if not st.session_state.options_weak:
                cor = clean_meaning(qw.get('meaning', ''))
                others = list(set([clean_meaning(w.get('meaning', '')) for w in valid_words if w.get('word', '') != qw.get('word', '')]))
                st.session_state.options_weak = random.sample(others, min(3, len(others))) + [cor] if len(others) >= 3 else others + [cor]
                random.shuffle(st.session_state.options_weak)
                st.session_state.correct_m_weak = cor

            if not st.session_state.answered_weak:
                ans_w = st.radio("正しい意味は？", st.session_state.options_weak, key=f"rw_{qw.get('word', '')}")
                ca, cb = st.columns(2)
                if ca.button("回答確定", use_container_width=True, key="btn_w_ans"):
                    st.session_state.answered_weak = True
                    st.session_state.is_correct_now_weak = (ans_w == st.session_state.correct_m_weak)
                    update_word(qw.get('word', ''), "weak_test", st.session_state.is_correct_now_weak)
                    if st.session_state.is_correct_now_weak: st.toast('🔥 苦手を一つ克服しました！')
                    st.rerun()
                if cb.button("❓ わからない", use_container_width=True, key="btn_w_dunno"):
                    st.session_state.answered_weak = True
                    st.session_state.is_correct_now_weak = False
                    update_word(qw.get('word', ''), "weak_test", False)
                    st.rerun()
            else:
                if st.session_state.is_correct_now_weak:
                    st.success("正解！ 苦手リストから外れました。")
                    render_audio_button(qw.get('word', ''))
                    st.caption(f"📊 現在のレベル: {qw.get('level', 0)} | 連続ミス: {qw.get('wrong_count', 0)}回 | 累計ミス: {qw.get('total_wrong_count', 0)}回")
                    if st.button("次の問題へ👉", use_container_width=True, key="btn_w_next_o"):
                        del st.session_state.c_weak; st.session_state.answered_weak = False; st.session_state.options_weak = []; st.rerun()
                else:
                    st.error("不正解... まだまだ苦手なようです。")
                    st.info(f"💡 正解: **{qw.get('meaning', '')}**")
                    render_audio_button(qw.get('word', ''))
                    st.caption(f"📊 現在のレベル: {qw.get('level', 0)} | 連続ミス: {qw.get('wrong_count', 0)}回 | 累計ミス: {qw.get('total_wrong_count', 0)}回")
                   
                    st.markdown("---")
                    user_memo_input = st.text_input("📝 メモや語呂合わせを編集", value=qw.get('user_mnemonic', ''), key=f"weak_memo_{qw.get('word', '')}")
                   
                    if st.button("💾 メモを保存して次の問題へ 👉", use_container_width=True, key="btn_w_next_x_save", type="primary"):
                        all_d = load_data()
                        for w in all_d:
                            if w.get('word') == qw.get('word', ''): w['user_mnemonic'] = user_memo_input
                        save_data(all_d)
                        del st.session_state.c_weak; st.session_state.answered_weak = False; st.session_state.options_weak = []; st.rerun()
                           
        elif weak_mode == "🃏 フラッシュカードで確認":
            if 'c_weak_flash' not in st.session_state: st.session_state.c_weak_flash = random.choice(weak_pool)
            qw_f = st.session_state.c_weak_flash
            st.markdown(f'<div class="word-card"><div class="word-display">{qw_f.get("word", "")}</div></div>', unsafe_allow_html=True)
            with st.expander("👀 答えを見る"):
                st.info(f"意味: {qw_f.get('meaning', '不明')}")
                render_audio_button(qw_f.get('word', ''))
                st.caption(f"📊 現在のレベル: {qw_f.get('level', 0)} | 連続ミス: {qw_f.get('wrong_count', 0)}回 | 累計ミス: {qw_f.get('total_wrong_count', 0)}回")
               
                user_memo_input_flash = st.text_input("📝 マイメモを編集 (入力で自動更新)", value=qw_f.get('user_mnemonic', ''), key=f"flash_memo_{qw_f.get('word', '')}")
                if user_memo_input_flash != qw_f.get('user_mnemonic', ''):
                    all_d = load_data()
                    for w in all_d:
                        if w.get('word') == qw_f.get('word', ''): w['user_mnemonic'] = user_memo_input_flash
                    save_data(all_d)
                    st.session_state.c_weak_flash['user_mnemonic'] = user_memo_input_flash

                if qw_f.get('ai_note'): st.write(f"💡 {qw_f.get('ai_note', '')}")
           
            c1, c2 = st.columns(2)
            if c1.button("✅ 完璧に覚えた！(苦手を外す)", use_container_width=True, key="btn_f_ok"):
                update_word(qw_f.get('word', ''), "weak_test", True)
                del st.session_state.c_weak_flash; st.toast('🔥 苦手を一つ克服しました！'); st.rerun()
            if c2.button("👉 まだ不安 (そのまま残す)", use_container_width=True, key="btn_f_ng"):
                update_word(qw_f.get('word', ''), "weak_test", False)
                del st.session_state.c_weak_flash; st.rerun()
    else: st.info("現在、苦手な単語はありません。素晴らしい！")

# --- [マスタータブ] ---
with tabs[4]:
    if master_pool:
        st.success(f"👑 これまでに {len(master_pool)} 個の単語をマスターしました！")
        st.dataframe(pd.DataFrame([{"Word": w.get("word", ""), "Meaning": w.get("meaning", "")} for w in master_pool]), use_container_width=True)
    else: st.write("エビングハウスの復習を重ねて、レベル5以上になるとここに表示されます！")

# --- [進捗タブ] ---
with tabs[5]:
    st.subheader("📊 あなたの全体実績")
    col1, col2, col3 = st.columns(3)
    col1.metric("有効な登録単語数", len(valid_words), "words")
    col2.metric("マスターした単語", len(master_pool), "mastered!" if len(master_pool)>0 else "")
    col3.metric("総獲得XP", total_xp, "XP")
    st.markdown("---")
    if valid_words:
        levels = [int(w.get('level') or 0) for w in valid_words]
        st.bar_chart(pd.Series(levels).value_counts().sort_index())

# --- [記録タブ] ---
with tabs[6]:
    st.subheader("📅 過去30日間の学習カレンダー ＆ 総合スコア")
    dates_30 = []; test_counts = []; learn_counts = []; applied_counts = []
    scores = []; accuracies = []
   
    for i in range(29, -1, -1):
        d = str(today_date - timedelta(days=i))
        dates_30.append(d[-5:].replace('-', '/'))
        day_data = history_data.get(d, {})
       
        tc = day_data.get("test_count", 0)
        lc = day_data.get("learned_count", 0)
        ac = day_data.get("applied_count", 0)
        cc = day_data.get("correct_test_count", 0)
       
        test_counts.append(tc); learn_counts.append(lc); applied_counts.append(ac)
       
        acc = int((cc / tc) * 100) if tc > 0 else 0
        accuracies.append(acc)
       
        base_score = (lc * 3) + (ac * 2) + (tc * 1)
        acc_ratio = (cc / tc) if tc > 0 else 1.0
        daily_score = int(base_score * acc_ratio)
        scores.append(daily_score)
       
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("今日の総合スコア", f"{scores[-1]} pt")
    c2.metric("今日のテスト正答率", f"{accuracies[-1]} %")
    c3.metric("今日の応用トレーニング", f"{applied_counts[-1]} 問")
    today_achieved_rate = min(100, int((tested_today / target_q) * 100)) if target_q > 0 else 0
    c4.metric("今日の目標達成率", f"{today_achieved_rate} %")
   
    st.markdown("<br>### 🏆 総合学習スコアの推移", unsafe_allow_html=True)
    df_score = pd.DataFrame({"日付": dates_30, "学習スコア": scores}).set_index("日付")
    st.line_chart(df_score, color="#eab308")
   
    st.markdown("### 📊 学習アクションの内訳")
    df_breakdown = pd.DataFrame({
        "日付": dates_30,
        "📝 テスト(問)": test_counts,
        "📖 新規学習(語)": learn_counts,
        "🌟 応用(問)": applied_counts
    }).set_index("日付")
    st.bar_chart(df_breakdown, color=["#00f2fe", "#10b981", "#a855f7"])

# --- [管理タブ] ---
with tabs[7]:
    st.subheader("🛠️ 単語帳の管理・追加")
   
    with st.form("add_word_form", clear_on_submit=True):
        cols = st.columns([2, 3, 1])
        new_word = cols[0].text_input("英単語 (例: geothermal)")
        new_meaning = cols[1].text_input("意味 (例: 地熱の)")
        submit_add = cols[2].form_submit_button("➕ 追加")
       
        if submit_add and new_word and new_meaning:
            data = load_data()
            if not any(w.get('word', '').lower() == new_word.lower() for w in data):
                data.append({
                    "word": new_word, "meaning": new_meaning, "level": 0,
                    "wrong_count": 0, "total_wrong_count": 0, "next_review": "", "last_studied": "",
                    "last_tested_date": "", "ai_note": "", "user_mnemonic": ""
                })
                save_data(data)
                st.toast(f"🎉 「{new_word}」を追加しました！")
                st.rerun()
            else: st.error("⚠️ その単語は既に登録されています！")

    with st.expander("📦 AIが作ったデータを一括追加する (JSONインポート)"):
        bulk_json = st.text_area("ここにデータを貼り付け", height=150)
        if st.button("🚀 一括追加を実行！", type="primary"):
            if bulk_json.strip():
                try:
                    new_words = json.loads(bulk_json)
                    if isinstance(new_words, list):
                        current_data = load_data()
                        existing_words = {w.get('word', '').lower() for w in current_data}
                        added_count = 0
                        for nw in new_words:
                            if nw.get('word', '').lower() not in existing_words:
                                current_data.append(normalize_word_data(nw))
                                added_count += 1
                        if added_count > 0:
                            save_data(current_data)
                            sync_to_sheet(show_spinner=True)
                            st.success(f"🎉 新しく {added_count} 個の単語を追加し、スプレッドシートにも保存しました！")
                            st.rerun()
                        else: st.warning("追加できる新しい単語がありませんでした。")
                    else: st.error("データが正しいリスト形式になっていません。")
                except Exception as e: st.error(f"フォーマットエラー: {e}")
            else: st.warning("データを貼り付けてください。")

    st.markdown("---")
    st.write("💡 メニューから簡単に並べ替えができるようになりました！表のセルをクリックして直接編集も可能です。")
    if all_words:
        st.markdown("### 🔍 単語の検索と絞り込み")
        c1, c2 = st.columns(2)
        search_q = c1.text_input("単語や意味で検索 (例: 鉄, steel)", "")
        filter_opt = c2.selectbox("絞り込み", ["すべて表示", "🔥 苦手な単語 (間違え1回以上)", "📖 未学習 (レベル0)", "👑 マスター済 (レベル5以上)"])

        safe_words = []
        for w in all_words:
            if search_q.lower() not in str(w.get('word', '')).lower() and search_q.lower() not in str(w.get('meaning', '')).lower(): continue
            lvl = int(w.get('level', 0) or 0); wrg = int(w.get('wrong_count', 0) or 0); t_wrg = int(w.get('total_wrong_count', 0) or 0)
            if filter_opt == "🔥 苦手な単語 (間違え1回以上)" and wrg == 0: continue
            if filter_opt == "📖 未学習 (レベル0)" and lvl > 0: continue
            if filter_opt == "👑 マスター済 (レベル5以上)" and lvl < 5: continue

            safe_words.append({
                'word': w.get('word', ''), 'meaning': w.get('meaning', ''), 'user_mnemonic': w.get('user_mnemonic', ''),
                'level': lvl, 'next_review': w.get('next_review', ''), 'last_studied': w.get('last_studied', ''),
                'wrong_count': wrg, 'total_wrong_count': t_wrg
            })
       
        df_display = pd.DataFrame(safe_words)
        if not df_display.empty:
            sort_option = st.selectbox("🔄 表の並べ替え", ["追加順（そのまま）", "間違えた回数が多い順（累計ミス回数）", "レベルが高い順（学習済みを上に）", "レベルが低い順（未学習は一番下）", "復習日が近い順", "アルファベット順"])
           
            if sort_option == "間違えた回数が多い順（累計ミス回数）": df_display = df_display.sort_values(by="total_wrong_count", ascending=False)
            elif sort_option == "レベルが高い順（学習済みを上に）": df_display = df_display.sort_values(by="level", ascending=False)
            elif sort_option == "レベルが低い順（未学習は一番下）":
                df_display['sort_level'] = df_display['level'].apply(lambda x: 999 if x == 0 else x)
                df_display = df_display.sort_values(by="sort_level", ascending=True).drop(columns=['sort_level'])
            elif sort_option == "復習日が近い順":
                df_display['sort_date'] = df_display['next_review'].replace('', '9999-12-31')
                df_display = df_display.sort_values(by="sort_date", ascending=True).drop(columns=['sort_date'])
            elif sort_option == "アルファベット順": df_display = df_display.sort_values(by="word", ascending=True)
           
            edited_df = st.data_editor(df_display, num_rows="dynamic", use_container_width=True, key="word_editor")
           
            if st.button("💾 表の変更をセーブ", type="primary"):
                edited_records = edited_df.to_dict('records')
                edited_dict = {row.get('word', ''): row for row in edited_records if row.get('word', '')}
                final_data = []
                for w in all_words:
                    word_key = w.get('word', '')
                    if not word_key: continue
                    if word_key in edited_dict: w.update(edited_dict[word_key])
                    final_data.append(w)
               
                original_keys = {w.get('word', '') for w in all_words}
                for row in edited_records:
                    word_key = row.get('word', '')
                    if word_key and word_key not in original_keys:
                        row['next_review'] = ""; row['last_studied'] = ""; row['last_tested_date'] = ""; row['ai_note'] = ""
                        final_data.append(row)
                       
                save_data(final_data)
                st.success("✅ 単語帳のデータを更新しました！")
                st.rerun()
        else: st.info("条件に一致する単語が見つかりませんでした。")
