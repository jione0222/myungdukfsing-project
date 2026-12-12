# 공부 시간 측정 디스코드 봇

스터디원이 음성 채널에 들어가면 공부 시간을 자동으로 재고, 내 기록·순위·지금 공부 중인 사람을 보여 주는 봇.

## 측정 규칙
- 채널 종류는 관리자가 `/채널설정`으로 정한다: **캠 공부 / 일반 공부 / 측정 안 함**. 정하지 않은 음성 채널은 일반 공부, 서버의 잠수(AFK) 채널은 측정 안 함.
- 캠 채널에서 **캠을 켠 동안만** 캠 공부, 캠을 끄면 일반 공부로 기록한다(디스코드 음성 상태 `self_video`).
- 채널을 옮기거나 캠을 켜고 끄면, 그 시각부터 기록 종류가 바뀐다. 마이크·헤드셋을 끄고 켜는 건 상관없다.
- 봇 계정은 측정하지 않는다. 1분이 안 되는 짧은 기록도 모두 저장한다(1분 미만은 '45초'처럼 보인다).
- 하루는 한국 시간 새벽 4시에 시작한다(`/하루시작`으로 변경). 경계를 넘긴 공부는 날짜별로 나눠 저장한다.
- 봇은 1분마다 '아직 공부 중'을 저장한다. 봇이 갑자기 꺼져도 마지막 저장 시각까지의 기록은 남고, 다시 켜지면 그때 음성 채널에 있는 사람부터 새로 잰다.

## 명령어
| 명령어 | 설명 |
|---|---|
| `/내기록 [기간]` | 오늘 / 이번 주(요일별 막대그래프) / 이번 달 / 전체. 캠·일반·합계 |
| `/순위 [기간] [기준]` | 오늘 / 이번 주 / 이번 달, 전체 / 캠 공부 / 일반 공부. 상위 10명 + 내 순위 |
| `/공부중` | 지금 공부 중인 사람, 이번에 앉은 뒤 시간, 오늘 합계 |
| `/채널목록` | 음성 채널마다 정해진 종류 |
| `/채널설정 채널 종류` | (관리자: 서버 관리 권한) 채널 종류 정하기 |
| `/하루시작 [시] [분]` | (관리자) 하루 시작 시각 보기·바꾸기 |

## 디스코드에서 봇 만들기
1. https://discord.com/developers/applications → **New Application** → 이름 입력.
2. 왼쪽 **Bot** → **Reset Token** → 나온 토큰을 복사해 둔다(다시 볼 수 없음. 남에게 보여 주지 말 것).
3. 같은 **Bot** 화면 아래 **Privileged Gateway Intents**에서 **SERVER MEMBERS INTENT**를 켜고 **Save Changes**.
4. 왼쪽 **OAuth2** → **OAuth2 URL Generator**: Scopes에 `bot`, `applications.commands`, Bot Permissions에 `View Channels`, `Send Messages`, `Embed Links`. 아래 주소를 열어 스터디 서버에 초대한다.

## 실행하기 (내 컴퓨터, 윈도우)
파이썬 3.10 이상 필요. 이 폴더에서:
```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```
`.env`의 `DISCORD_TOKEN=` 뒤에 토큰을 붙여 넣고 저장한 뒤:
```
python -m studybot
```
맥·리눅스는 `source .venv/bin/activate`, `cp .env.example .env`.

기록은 `data/study.db` 파일 하나에 저장된다. 이 파일을 지우면 기록이 사라진다.

## 구글 클라우드 무료 서버에 올리기 (24시간)
무료 조건: `e2-micro` 한 대, 미국 지역(`us-west1`·`us-central1`·`us-east1`), **표준** 영구 디스크 30GB까지. 하나라도 다르면 요금이 나온다.

1. https://console.cloud.google.com → **Compute Engine** → **VM 인스턴스** → **인스턴스 만들기**
2. 이름 `studybot`, 리전 `us-west1`(오리건), 머신 유형 **E2 → e2-micro**
3. **OS 및 스토리지 → 변경**: 운영체제 **Debian 12**, 부팅 디스크 유형 **표준 영구 디스크**, 크기 10GB
4. 데이터 보호(백업·스냅샷)는 **없음**, 방화벽의 HTTP·HTTPS는 체크하지 않음(봇은 필요 없음)
5. 오른쪽 월 예상 비용에 무료 등급 안내가 있는지 확인 → **만들기**
6. 만들어진 서버 줄의 **SSH** 버튼 → 열린 검은 창에서(Debian에는 git이 없어서 먼저 설치):
```
sudo apt-get update && sudo apt-get install -y git
git clone https://github.com/jione0222/myungdukfsing-project studybot
cd studybot
bash deploy/setup_server.sh
```
토큰을 물어보면 붙여 넣고 Enter. 끝에 ✅가 나오면 완료.

새 코드로 바꾸기: `cd studybot && git pull && bash deploy/setup_server.sh`
기록 보기: `sudo journalctl -u studybot -n 30 --no-pager`
기록 파일 백업: `~/studybot/data/study.db` (SSH 창 오른쪽 위 메뉴의 '파일 다운로드')

## 시험
```
pip install -r requirements-dev.txt
python -m pytest
```
디스코드에 연결하지 않고 가짜 서버·멤버로 측정 규칙과 명령어를 확인한다.

## 코드 구조
- `studybot/timeutil.py` 하루 경계·날짜 나누기·시간 글자
- `studybot/db.py` SQLite 저장소
- `studybot/tracker.py` 측정 규칙(디스코드와 상관없음)
- `studybot/render.py` 막대그래프·순위 글자
- `studybot/bot.py` 디스코드 이벤트와 슬래시 명령어
- `studybot/__main__.py` 실행 시작점
