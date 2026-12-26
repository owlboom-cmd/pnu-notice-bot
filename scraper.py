import os
import re
import json
import requests
import urllib3

from pathlib import Path
from urllib.parse import urljoin, urlparse, parse_qs
from bs4 import BeautifulSoup


# ========================================
# 1. 기본 설정
# ========================================

TOKEN = os.environ.get("TELEGRAM_TOKEN")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")
NTFY_TOPIC = os.environ.get("NTFY_TOPIC")

STATE_FILE = Path("notice_state.json")
MAX_HISTORY = 300

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}

session = requests.Session()
session.headers.update(HEADERS)

# 부산대학교 기계공학부 공지사항
URL_ME = "https://me.pusan.ac.kr/new/sub05/sub01_01.php"

# 부산대학교 대학본부 공지사항
URL_MAIN = "https://www.pusan.ac.kr/kor/CMS/Board/Board.do?mCode=MN095"

# 부산대학교 학생성공개발원 공지사항
URL_SUCCESS = "https://job.pusan.ac.kr/ko/notice/notice"

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


# ========================================
# 2. Telegram 메시지 전송
# ========================================

def send_message(text):
    if not TOKEN or not CHAT_ID:
        raise ValueError("텔레그램 환경변수가 설정되지 않았습니다.")

    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"

    response = requests.post(
        url,
        data={
            "chat_id": CHAT_ID,
            "text": text
        },
        timeout=15
    )

    response.raise_for_status()
    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(f"Telegram 전송 실패: {result}")


# ========================================
# 2-1. ntfy 메시지 전송
# ========================================

def send_ntfy_message(text):
    if not NTFY_TOPIC:
        print("NTFY_TOPIC이 설정되지 않았습니다.")
        return

    try:
        response = requests.post(
            "https://ntfy.sh/",
            json={
                "topic": NTFY_TOPIC,
                "title": "부산대학교 공지 알림",
                "message": text,
                "priority": 3,
                "tags": ["school"]
            },
            timeout=15
        )

        response.raise_for_status()
        print("ntfy 알림 전송 성공")

    except Exception as e:
        print(f"ntfy 알림 전송 실패: {e}")


# ========================================
# 3. 기존 공지 기록 불러오기
# ========================================

def load_state():
    if not STATE_FILE.exists():
        return {}

    try:
        with STATE_FILE.open("r", encoding="utf-8") as f:
            return json.load(f)

    except (json.JSONDecodeError, OSError) as e:
        raise RuntimeError(f"공지 기록 파일 오류: {e}")


# ========================================
# 4. 공지 기록 저장
# ========================================

def save_state(state):
    temp_file = STATE_FILE.with_suffix(".tmp")

    with temp_file.open("w", encoding="utf-8") as f:
        json.dump(
            state,
            f,
            ensure_ascii=False,
            indent=2
        )

    temp_file.replace(STATE_FILE)


# ========================================
# 5. 게시글 고유번호 추출
# ========================================

def get_post_id(link):
    parsed = urlparse(link)
    params = parse_qs(parsed.query)

    keys = [
        "idx",
        "no",
        "seq",
        "articleNo",
        "nttId",
        "boardSeq",
        "bbsSeq",
        "boardNo",
        "postNo"
    ]

    for key in keys:
        if key in params:
            return str(params[key][0])

    # JavaScript 링크에서 숫자 추출
    if link.lower().startswith("javascript"):
        match = re.search(r"\d+", link)
        if match:
            return match.group()

    # 게시글 번호를 찾지 못하면 URL 자체를 사용
    return link


# ========================================
# 6. 게시 날짜 추출
# ========================================

def get_post_date(row):
    date_pattern = (
        r"\d{4}[-./]\d{1,2}[-./]\d{1,2}"
        r"|\d{2}[-./]\d{1,2}[-./]\d{1,2}"
    )

    for td in row.select("td"):
        text = td.get_text(" ", strip=True)
        match = re.search(date_pattern, text)

        if match:
            return match.group()

    return "날짜 정보 없음"


# ========================================
# 7. 기계공학부 공지사항 크롤링
# ========================================

def get_me_notices():
    response = session.get(
        URL_ME,
        timeout=20,
        verify=False
    )
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    notices = []

    rows = soup.select("table tr")

    for row in rows:
        tds = row.select("td")

        if len(tds) < 4:
            continue

        title_tag = None

        for td in tds:
            a_tag = td.select_one("a")

            if a_tag and a_tag.get_text(strip=True):
                title_tag = a_tag
                break

        if not title_tag:
            continue

        title = re.sub(
            r"\s+",
            " ",
            title_tag.get_text(" ", strip=True)
        )

        link = title_tag.get("href", "").strip()

        if not link:
            continue

        if "javascript" in link.lower():
            post_id = get_post_id(link)
            full_link = f"{URL_ME}?mode=read&idx={post_id}"
        else:
            full_link = urljoin(URL_ME, link)
            post_id = get_post_id(full_link)

        notices.append({
            "id": post_id,
            "title": title,
            "date": get_post_date(row),
            "link": full_link,
            "source": "기계공학부"
        })

    return notices


# ========================================
# 8. 부산대학교 대학본부 공지사항 크롤링
# ========================================

def get_main_notices():
    response = session.get(
        URL_MAIN,
        timeout=20
    )
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    notices = []

    rows = soup.select(
        ".board-list-table tbody tr, "
        "table.board-list tbody tr"
    )

    for row in rows:
        title_tag = row.select_one(
            "td.subject a, .subject a, a"
        )

        if not title_tag:
            continue

        title = re.sub(
            r"\s+",
            " ",
            title_tag.get_text(" ", strip=True)
        )

        link = title_tag.get("href", "").strip()

        if not title or not link:
            continue

        full_link = urljoin(URL_MAIN, link)
        post_id = get_post_id(full_link)

        notices.append({
            "id": post_id,
            "title": title,
            "date": get_post_date(row),
            "link": full_link,
            "source": "부산대학교"
        })

    return notices


# ========================================
# 9. 부산대학교 학생성공개발원 공지사항 크롤링
# ========================================

def get_student_success_notices():
    """학생성공개발원 공지사항 첫 페이지에서 게시글을 수집합니다."""
    response = session.get(URL_SUCCESS, timeout=25)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    notices = []
    seen_ids = set()

    # 상세 페이지 주소 형식: /ko/notice/notice/view/게시글번호
    for title_tag in soup.select('a[href*="/ko/notice/notice/view/"]'):
        href = title_tag.get("href", "").strip()
        match = re.search(r"/ko/notice/notice/view/(\d+)", href)
        title = re.sub(r"\s+", " ", title_tag.get_text(" ", strip=True)).strip()

        if not match or not title:
            continue

        post_id = match.group(1)
        if post_id in seen_ids:
            continue

        full_link = urljoin(URL_SUCCESS, href)

        # 게시글 링크가 들어 있는 행/항목 주변에서 등록일 추출
        parent = title_tag
        date_text = "날짜 정보 없음"
        for _ in range(5):
            if parent is None:
                break
            parent_text = parent.get_text(" ", strip=True)
            date_match = re.search(
                r"\d{4}[-./]\d{1,2}[-./]\d{1,2}(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?",
                parent_text,
            )
            if date_match:
                date_text = date_match.group(0)
                break
            parent = parent.parent

        seen_ids.add(post_id)
        notices.append({
            "id": post_id,
            "title": title,
            "date": date_text,
            "link": full_link,
            "source": "학생성공개발원",
        })

    print(f"[student_success] 수집한 공지 {len(notices)}개")
    if not notices:
        raise RuntimeError(
            "학생성공개발원 공지를 찾지 못했습니다. "
            "홈페이지 구조나 공지사항 주소가 변경되었는지 확인해야 합니다."
        )

    return notices


# ========================================
# 10. 새로운 공지사항 확인
# ========================================

def check_new_notices(notices, previous_ids):
    previous = set(previous_ids)

    new_notices = [
        notice
        for notice in notices
        if notice["id"] not in previous
    ]

    # 오래된 공지부터 전송
    return list(reversed(new_notices))


# ========================================
# 11. 메인 실행
# ========================================

def main():
    print("================================")
    print("부산대학교 공지 확인 시작")
    print("================================")

    state = load_state()

    # 홈페이지별 독립적인 기록 관리
    sources = [
        ("me", get_me_notices),
        ("main", get_main_notices),
        ("student_success", get_student_success_notices),
    ]

    for key, scraper in sources:
        try:
            print(f"\n[{key}] 공지사항 수집 중...")

            # 공지사항 수집
            notices = scraper()

            if not notices:
                print(f"[{key}] 공지를 찾지 못했습니다.")
                continue

            print(f"[{key}] 전체 공지 {len(notices)}개 발견")

            # 최초 실행 또는 해당 사이트의 최초 성공 실행
            if key not in state:
                state[key] = [
                    notice["id"]
                    for notice in notices
                ][:MAX_HISTORY]

                print(
                    f"[{key}] 기존 공지를 기준점으로 등록했습니다. "
                    "다음 실행부터 신규 공지를 알립니다."
                )
                continue

            # 기존 공지 번호 불러오기
            previous_ids = state[key]

            # 새로운 공지 확인
            new_notices = check_new_notices(
                notices,
                previous_ids
            )

            print(
                f"[{key}] 새로운 공지 {len(new_notices)}개 발견"
            )

            # 새로운 공지 전송
            for notice in new_notices:
                message = (
                    f"📢 신규 공지사항 알림\n\n"
                    f"📍 게시판: {notice['source']}\n"
                    f"📌 제목: {notice['title']}\n"
                    f"📅 게시 날짜/마감: {notice['date']}\n\n"
                    f"🔗 공지 원문:\n"
                    f"{notice['link']}"
                )

                # Telegram 알림 전송
                send_message(message)

                # ntfy 알림 전송
                send_ntfy_message(message)

                print(f"전송 완료: {notice['title']}")

            # 기존 기록과 새로운 공지 기록 합치기
            new_ids = [
                notice["id"]
                for notice in notices
            ]

            combined = list(dict.fromkeys(
                new_ids + previous_ids
            ))

            # 최대 300개까지 저장
            state[key] = combined[:MAX_HISTORY]

        except Exception as e:
            print(f"[{key}] 오류 발생: {e}")
            # 오류가 발생하면 기존 기록 유지
            continue

    # 공지 기록 저장
    save_state(state)

    print("\n================================")
    print("공지사항 확인 종료")
    print("================================")


# ========================================
# 12. 프로그램 시작
# ========================================

if __name__ == "__main__":
    main()
