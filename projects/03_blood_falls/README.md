# #03 피 흘리는 빙하의 정체는? (블러드 폴스, 몰랐지구)

- 결과물: [`output/03_blood_falls_v1.mp4`](../../output/03_blood_falls_v1.mp4) (1080×1920, 30fps, 26.2초, -14 LUFS)
- 미리보기 컷 시트: [`output/03_blood_falls_v1_contact.jpg`](../../output/03_blood_falls_v1_contact.jpg)
- 음성: #01·#02와 같은 `ko-KR-InJoonNeural`, 피치 -2Hz. 속도는 피드백에 따라 +30%로 올림(이전 +20%), 문장 사이 0.06초
- 화면: 실제 사진 4컷(NSF 퍼블릭 도메인) + 퀴즈 화면 + 도표 2컷. AI 생성 장면 없음

## 1. 대본과 타임라인 (퀴즈형)

| 시간 | 내레이션 | 화면 |
|---|---|---|
| 0.0–2.3 | **남극의 빙하에서, 피가 흘러내리고 있습니다.** (큰 훅 자막, "피"만 빨간색) | 실제 사진 전체 화면: 붉은 폭포 |
| 2.3–4.8 | 사실 피는 아니지만, '블러드 폴스'라는 폭포죠! | 항공 사진 + "블러드 폴스 · 남극 테일러 빙하" 핀 (쿵) |
| 4.8–6.3 | 그럼 왜 이렇게 붉을까요? | 사진 박스: 사람과 비교한 크기 |
| 6.3–9.6 | (내레이션 없음) | **퀴즈**: 위(1번 색소 → 구독 + 유튜브 스타일 아이콘) / 아래(2번 철분 산화 → 좋아요 + 👍) 동시에. 초시계 3초(6.6–9.6) + 째깍 소리, 3·2·1 숫자. 초시계가 도는 동안 퀴즈 전체가 위아래로 살짝 둥실거림(12px, 1초 주기, 째깍 소리에 맞춤) |
| 9.6–11.1 | 정답은 바로 두 번째입니다! | 1번 회색 + ✗, 2번 초록 테두리 + "정답!" (띵) |
| 11.1–15.8 | 빙하 아래에 갇혀 있던 철분이 풍부한 짠물이 밖으로 나오면서 산소와 반응해 붉게 변하는 것이죠. | 도표: 빙하 단면, 갇힌 짠물이 새어 나와 산소를 만나 붉게 (띵) |
| 15.8–20.3 | 더 놀라운 건, 빛도 산소도 없는 그 물에서 미생물이 17종 넘게 발견됐다는 거예요. | 도표: "빛 없음" "산소 거의 없음", 빛나는 미생물, "미생물 17종 넘게 발견!" (띵) |
| 20.3–22.7 | 지구에는 정말 신기한 자연현상이 많습니다! | 실제 사진: 테일러 계곡 |
| 22.7–26.2 | 다음에는 또 어떤 주제로 탐구할까요? **댓글로** 알려주세요! | 같은 사진, "댓글로 알려주세요" 자막이 끝까지 남음 |

- 구독·좋아요 유도는 엔드카드 대신 퀴즈 답(1번=구독, 2번=좋아요)으로 넣음.
- 퀴즈는 질문 자막이 사라진 뒤 시작(`after: "L3"`, `after_offset: 0.16`), 초시계는 `timer_start`부터 정답 발표 직전까지 정확히 3초.
- 자막은 따옴표를 빼고 표시(`caption_replace`). 정답 발표 줄(L6)은 자막 대신 패널 연출로 보여 줌(`"caption": false`).

## 2. 사실 확인

| 내용 | 근거 |
|---|---|
| 테일러 빙하 끝에서 웨스트 레이크 보니로 흘러나오는 철분 많은 소금물이 공기와 만나 산화해 붉어짐 | [Wikipedia: Blood Falls](https://en.wikipedia.org/wiki/Blood_Falls), [Scientific American](https://scientificamerican.com/article/how-antarcticas-blood-falls-came-to-be) |
| 오답 보기 "색소" — 1911년 발견 당시 붉은 조류(색소) 때문이라고 봤으나 틀림 | 위와 같음 |
| 빛 없음, 산소 거의 없음, 미생물 최소 17종 (2009년 연구) | [Harvard Gazette](https://news.harvard.edu/gazette/story/2009/04/microbes-thrive-under-antarctic-glacier), [NASA Astrobiology](https://astrobiology.nasa.gov/news/life-at-blood-falls/) |
| 화면 표기는 "산소 거의 없음" (내레이션은 "빛도 산소도 없는") | 원 연구 표현이 "almost no oxygen" |

이 환경에서는 위키백과 원문을 직접 열 수 없어 검색 결과 요약과 Commons 정보로 확인함. 업로드 전에 원문 재확인 권장.

## 3. 사용한 자료와 라이선스

| 자료 | 출처 | 라이선스 |
|---|---|---|
| 실제 사진 4장 `assets/real/bloodfalls_*` | Peter Rejcek, Peter West / NSF (U.S. Antarctic Program), Wikimedia Commons | 퍼블릭 도메인 |
| 퀴즈 아이콘 `assets/icons/youtube.png`, `like.png` | `tools/make_icons.js`로 직접 그림. 👍은 Material Design Icons "thumb-up" | Apache 2.0 |
| 도표, 배경음악, 효과음(초시계 포함) | 코드로 직접 그림/합성 | 저작권 문제 없음 |

설명란 예시:
```
#남극 #블러드폴스 #지구
남극 빙하에서 피처럼 붉은 물이 흘러나오는 이유.

사진: Peter Rejcek, Peter West / NSF (퍼블릭 도메인), Wikimedia Commons
```
AI 생성 장면이 없으므로 "변경되거나 합성된 콘텐츠"는 "아니요"로 둬도 됨 (도표는 설명용 그래픽).
