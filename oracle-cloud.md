# Oracle Cloud 배포 진행 상황

## 목적
Lambda 대신 Oracle Cloud Free Tier VM에서 trading bot 실행.
Binance API 키 IP 화이트리스트 문제 해결.

## 인프라
- 리전: 춘천 (ap-chuncheon-1)
- Shape: VM.Standard.E2.1.Micro (Always Free, AMD, 1 OCPU, 1GB RAM)
- OS: Ubuntu 22.04
- Reserved Public IP: **158.179.165.62**
- Username: ubuntu
- SSH 키: `ssh-key-2026-04-09.key`

## 접속
```bash
ssh -i /home/yj/ssh-key-2026-04-09.key ubuntu@158.179.165.62
```

## 현재 상태 (2026-04-09)
- **봇 실행 중** — `nohup python3 orchestrator/main.py --mode live --capital 150`
- 스케줄러: 1h cycle (매시 :01), 4h cycle (00/04/08/12/16/20:01 UTC)
- 상태 저장: 로컬 `state.json` (USE_LOCAL_STATE=true)
- Binance: LIVE 모드, 0 open positions로 시작

## 로그 확인
```bash
tail -f ~/trading_system/logs/nohup.log
```

## 봇 재시작
```bash
cd ~/trading_system && source venv/bin/activate
pkill -f "main.py"
nohup python3 orchestrator/main.py --mode live --capital 150 >> logs/nohup.log 2>&1 &
```

## .env 설정
```
BINANCE_API_KEY=<키>
BINANCE_SECRET=<시크릿>
TELEGRAM_TOKEN=
TELEGRAM_CHAT_ID=
USE_LOCAL_STATE=true
PAPER_MODE=false
CAPITAL_USDT=150
RISK_PER_TRADE=0.005
```

## AWS Lambda (비활성화 필요)
- Lambda 함수 `trading-bot` EventBridge 트리거 아직 비활성화 안 함
- 비활성화 명령:
  ```bash
  aws events disable-rule --name trading-bot-1h
  aws events disable-rule --name trading-bot-4h
  ```

## 완료된 작업
- [x] Oracle VM 생성 및 SSH 접속
- [x] Python 환경 설치 (python3-venv, pip)
- [x] 코드 rsync 배포
- [x] venv 생성 및 requirements.txt 설치
- [x] .env 설정 (USE_LOCAL_STATE=true)
- [x] 봇 실행 확인

## 남은 작업
- [x] Lambda EventBridge 트리거 비활성화
- [x] Binance API 키 교체 (IP 화이트리스트 158.179.165.62 등록 완료)
- [ ] 첫 사이클 실행 확인 (12:01 UTC)
