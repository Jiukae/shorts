# #02 하늘에 가장 가까운 산은 어디일까? (몰랐지구)

- 결과물: [`output/02_chimborazo_v1.mp4`](../../output/02_chimborazo_v1.mp4) (1080×1920, 30fps, 약 27.1초, -14 LUFS)
- 미리보기 컷 시트: [`output/02_chimborazo_v1_contact.jpg`](../../output/02_chimborazo_v1_contact.jpg)
- 음성: #01과 같은 `ko-KR-InJoonNeural`(성인 남성), 속도 +20%, 피치 -2Hz
- 화면: 코드로 그린 도표 5컷 + 침보라소 실제 사진 2컷 + AI 동작 영상 3컷

## 1. 대본과 타임라인

호기심을 끌도록 정답(침보라소)은 16.7초에야 공개합니다. 그 전까지는 "???"로 숨기고, 상단 제목도 "어디일까?"로 질문을 유지합니다.

| 시간 | 내레이션 | 화면 | 장치 |
|---|---|---|---|
| 0.0–2.6 | **하늘에 가장 가까운 산은 에베레스트가 아닙니다.** (큰 훅 자막) | AI: 구름 위로 솟은 설산 | 상식을 뒤집는 첫 문장 |
| 2.6–5.6 | 에베레스트보다 **2,500m** 넘게 **낮은** 산인데도요. | 도표: 두 산이 바다에서 솟아오름, "???" 산은 "2,586m 더 낮다" | 더 낮은데 더 가깝다? → 궁금증 증폭 |
| 5.6–8.4 | 바다 높이로 재면 에베레스트가 **1등** 맞습니다. | 도표: "바다 높이(해수면) 기준" + 에베레스트에 왕관·"해발 1위" (쿵) | 시청자가 아는 상식을 먼저 인정 |
| 8.4–10.8 | 문제는 지구가 **완벽한 공이** 아니라는 거예요. | AI: 우주에서 본 지구 | 반전의 실마리 |
| 10.8–14.4 | 하루 한 바퀴씩 도는 힘 때문에, **적도가** 바깥으로 **불룩**하거든요. | 도표: 자전하는 지구가 적도 쪽으로 불룩해짐(과장 표기) | 원리를 그림으로 |
| 14.4–16.7 | 그 불룩한 적도 위에 선 산이 바로, | 도표: 적도 위에 솟는 "?" 산 | 정답 직전 0.32초 멈춤 |
| 16.7–18.0 | 에콰도르의 **침보라소**. | **실제 사진**: 침보라소 | 정답 공개 |
| 18.0–21.3 | 지구 중심에서 재면 오히려 **2km** 넘게 **더 멉니다**. | 도표: 지구 중심에서 두 정상까지 선, "약 2km 더 멀다!" (띵) | 숫자로 확인 |
| 21.3–24.7 | 그래서 **하늘에** 가장 **가까운** 꼭대기는, 바로 이곳입니다. | **실제 사진**: 정상에 핀이 꽂힘 (쿵) | 첫 문장으로 돌아와 마무리 |
| 24.7–27.1 | (엔드카드) 몰랐다면 **구독**, [구독 버튼] / 알았다면 **좋아요!** [👍] | AI: 해 질 녘 구름 위 설산 | 요청을 퀴즈 답처럼 자연스럽게, 아이콘이 톡 튀어나온 뒤 눌리는 모션 |

- 쉼표 뒤 쉬는 시간: "때문에,"는 0.25초로 줄여 흐름을 살리고, 정답 직전 "바로,"와 "꼭대기는,"은 0.32초로 짧은 뜸을 둠(`scenes.json`의 `pauses`).
- 자막은 읽는 소리와 보이는 표기를 나눔: 내레이션은 "2,500미터"로 읽고 자막은 "2,500m"로 표시(`caption_replace`).
- 화면 아래 15%(y=1632 아래)는 비움. 장면 전환은 0.16초 줌 펀치.

## 2. 사실 확인

| 내용 | 근거 |
|---|---|
| 에베레스트 해발 약 8,849m, 침보라소 해발 약 6,263m (차이 2,586m) | [Wikipedia: Chimborazo](https://en.wikipedia.org/wiki/Chimborazo), [Wikipedia: Summits farthest from the Earth's center](https://en.wikipedia.org/wiki/Summits_farthest_from_the_Earth%27s_center) |
| 침보라소 정상은 지구 중심에서 약 6,384.4km, 에베레스트는 약 6,382.3km. 지표면에서 지구 중심으로부터 가장 먼 지점 | 위와 같음, [Library of Congress](https://blogs.loc.gov/maps/2020/11/extremities-of-the-earth-farthest-point-from-the-center-of-the-earth/), [Guinness World Records](https://www.guinnessworldrecords.com/world-records/66663-mountain-with-peak-farthest-from-earths-centre) |
| 차이는 자료마다 약간 다름: NOAA "2,072m 이상", 위키백과 2,163m → 영상에서는 "2km 넘게"로 표기 | [NOAA](https://oceanservice.noaa.gov/facts/highestpoint.html) |
| 자전 때문에 적도가 불룩함: 적도 반지름 약 6,378km, 극 반지름 약 6,357km (약 21km 차이) | NOAA, 위키백과 |

표현에 대한 메모: "하늘에 가장 가까운"은 비유이고, 정확한 의미는 "지구 중심에서 가장 먼"입니다. 영상 18초에서 이 뜻을 직접 설명합니다.
도표의 지구 모양은 이해를 돕기 위해 크게 과장했고, 화면에 "※ 실제 차이는 약 21km, 이해를 돕기 위해 과장한 그림"으로 표기했습니다.

## 3. 사용한 자료와 라이선스

| 자료 | 출처 | 라이선스 |
|---|---|---|
| `assets/real/chimborazo_lavoie_pd.jpg` | Philippe Lavoie, [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Chimborazo_volcan.JPG) | 퍼블릭 도메인 (출처 표기 의무는 없지만 화면과 설명란에 표기) |
| 도표 5컷 | `tools/diagrams.py`로 직접 그림 | 저작권 문제 없음 |
| AI 키프레임 / 동작 영상 | Lykon/dreamshaper-xl-lightning / Lightricks LTX-Video 2B 0.9.8 distilled | openrail++ / LTX-Video Open Weights License (연 매출 1천만 달러 미만 무료) |
| 배경음악·효과음 | `tools/audio.py`로 직접 합성 | 저작권 문제 없음 |
| 엔드카드 아이콘 `assets/icons/` | `tools/make_icons.js`로 직접 그림. 👍 모양은 Material Design Icons(Pictogrammers) "thumb-up" | Apache 2.0 (영상 내 표기 의무 없음) |
| 폰트 | Pretendard, Black Han Sans | SIL OFL 1.1 |

설명란 예시:
```
#지구 #에베레스트 #침보라소
에베레스트보다 2,500m 낮은데, 하늘에는 더 가까운 산이 있습니다.

사진: Philippe Lavoie (퍼블릭 도메인, Wikimedia Commons)
일부 장면은 AI로 생성한 영상입니다.
```

## 4. 업로드 메타데이터 제안
- 제목: `하늘에 가장 가까운 산은 에베레스트가 아니다` (21자) 또는 `에베레스트보다 하늘에 가까운 산` (16자)
- 업로드 시 "변경되거나 합성된 콘텐츠"를 "예"로 설정
