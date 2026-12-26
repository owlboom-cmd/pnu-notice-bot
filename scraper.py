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
