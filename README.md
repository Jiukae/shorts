# shorts

AI 기반 정보형 유튜브 쇼츠 제작 파이프라인. 채널: **몰랐지구** (지구에 관한, 몰랐던 흥미로운 사실)

| # | 주제 | 결과물 | 상태 |
|---|---|---|---|
| 01 | [푸바오가 중국에 간 진짜 이유](projects/01_fubao_china/README.md) | [`output/01_fubao_china_v2.mp4`](output/01_fubao_china_v2.mp4) | v2 업로드 완료 |
| 02 | [하늘에 가장 가까운 산은 어디일까? (침보라소)](projects/02_chimborazo/README.md) | [`output/02_chimborazo_v1.mp4`](output/02_chimborazo_v1.mp4) | v1 업로드 완료 |
| 03 | [피 흘리는 빙하의 정체는? (블러드 폴스)](projects/03_blood_falls/README.md) | [`output/03_blood_falls_v1.mp4`](output/03_blood_falls_v1.mp4) | v1 업로드 완료 |
| 04 | [겨울이 추운 진짜 이유는? (근일점)](projects/04_perihelion/README.md) | [`output/04_perihelion_v3.mp4`](output/04_perihelion_v3.mp4) | v3 업로드 완료 |
| 05 | [화산이 번개를 치는 이유 (화산 번개)](projects/05_volcanic_lightning/README.md) | [`output/05_volcanic_lightning_v1.mp4`](output/05_volcanic_lightning_v1.mp4) | v1 (검토 대기) |

## 구조
```
projects/<id>/scenes.json   대본(라인별 내레이션, 강조 단어) + 샷 목록(AI 프롬프트 / 실제 영상 구간)
projects/<id>/ai_images/    생성된 AI 키프레임 이미지
projects/<id>/ai_video/     키프레임으로 만든 2~3초 AI 동작 클립
projects/<id>/README.md     대본·구성 의도·레퍼런스 분석·사실 확인·출처
assets/real/                실제 영상/사진, NASA 지구 지도 (출처·라이선스는 assets/real/CREDITS.md와 각 프로젝트 README)
assets/fonts/               Pretendard, Black Han Sans (SIL OFL)
tools/tts.py                남성 TTS(edge-tts) + 단어 단위 타이밍
tools/gen_images.py         로컬 SDXL Lightning(CPU) + IP-Adapter로 캐릭터가 통일된 AI 키프레임 생성
tools/gen_video.py          LTX-Video(CPU)로 키프레임을 2~3초 동작 클립으로 변환
tools/render.py             1080x1920 합성: AI 동작 클립, 실제 영상/사진 박스(핀 표시), 고정 제목, 큰 훅 자막, 단어 동기화 자막, 도장·발도장 연출, 단계별 엔드카드
tools/diagrams.py           코드로 그리는 설명 도표(산 높이 비교, 자전하는 지구, 지구 중심 거리, 빙하 단면, 미생물, 태양-지구 궤도, 자전축, 햇빛 각도) — 단어 타이밍에 맞춰 움직임
tools/space3d.py            실사형 3D 우주 장면: NASA 위성 지도를 입힌 지구(자전·기울기·낮밤·대기), 태양, 별, 원근 궤도
tools/volcano.py            화산 번개 장면: 실제 사진·위성 영상 재생(번쩍임), 확대한 화산재 알갱이 충돌, 정전기와 번개, 화산재 기둥과 얼음, 기록 막대그래프
tools/quiz.py               위아래 분할 퀴즈 화면(답=구독/좋아요), 초시계, 정답 공개
tools/make_icons.js         구독·좋아요 아이콘 렌더링(Chromium)
tools/audio.py              배경음악/효과음(휙·쿵·띵·천둥·초시계) 직접 합성 + 덕킹 믹스
output/                     최종 mp4
```

## 빌드
```bash
pip install -r requirements.txt
P=projects/01_fubao_china
python tools/tts.py $P                 # 내레이션 + timeline.json
python tools/gen_images.py $P          # AI 키프레임 (없는 것만 생성)
python tools/gen_video.py $P           # AI 동작 클립 (없는 것만 생성, CPU에서 클립당 약 8분)
python tools/render.py $P --plan       # 컷 타이밍
python tools/audio.py $P               # BGM + 효과음 + 내레이션 믹스
python tools/render.py $P              # 영상 렌더
ffmpeg -i $P/build/video.mp4 -i $P/build/mix.wav -c:v copy -af loudnorm=I=-14:TP=-1.5:LRA=11 \
  -c:a aac -b:a 192k -ar 48000 -shortest output/01_fubao_china_v2.mp4
```
또는 한 번에: `./tools/build.sh projects/01_fubao_china output/01_fubao_china_v2.mp4`
네트워크: edge-tts는 `speech.platform.bing.com`, 모델 다운로드는 `huggingface.co`(+CDN)에 접속해야 합니다.
