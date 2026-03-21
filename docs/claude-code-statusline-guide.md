# Claude Code 상태 라인(Status Line) 설정 가이드

Claude Code 하단에 프로젝트 정보, 모델, 컨텍스트 사용량, 비용, API 한도를 실시간으로 표시하는 상태 라인을 설정하는 방법을 안내합니다.

## 완성 화면

```
📁 ~/PycharmProjects/us_stock
🌿 master  🤖 Opus 4.6 (1M context)  🏗 v2.1.81  🎯 default
🧠 Context Remaining: 63% [========-----]
🔥 $4.55 ($5.10/h)  5h:7%(2h0m)  7d:6%(120h0m)
```

| 항목 | 설명 |
|------|------|
| 📁 | 현재 작업 디렉토리 |
| 🌿 | Git 브랜치 |
| 🤖 | 사용 중인 모델명 |
| 🏗 | Claude Code 버전 |
| 🎯 | 출력 모드 (default, plan 등) |
| 🧠 | 컨텍스트 윈도우 잔여량 + 프로그레스바 |
| 🔥 | 세션 누적 비용 + 시간당 비용 |
| 5h / 7d | 5시간/7일 API 사용 한도 + 갱신까지 잔여시간 |

---

## 설정 방법

### 1단계: statusline.js 파일 생성

아래 내용을 `~/.claude/statusline.js`에 저장합니다.

- **Windows**: `%USERPROFILE%\.claude\statusline.js`
- **macOS/Linux**: `~/.claude/statusline.js`

```javascript
#!/usr/bin/env node
const { execSync } = require('child_process');
const path = require('path');

let input = '';
process.stdin.on('data', chunk => input += chunk);
process.stdin.on('end', () => {
    const data = JSON.parse(input);

    const RESET = '\x1b[0m';
    const BOLD = '\x1b[1m';
    const BLUE = '\x1b[34m';
    const GREEN = '\x1b[32m';
    const CYAN = '\x1b[36m';
    const YELLOW = '\x1b[33m';
    const MAGENTA = '\x1b[35m';
    const RED = '\x1b[31m';
    const DIM = '\x1b[2m';

    // --- Line 1: 디렉토리 ---
    const cwd = data.cwd || data.workspace?.current_dir || '';
    const homeDir = process.env.HOME || process.env.USERPROFILE || '';
    let dirDisplay = cwd;
    if (homeDir && cwd.startsWith(homeDir)) {
        dirDisplay = '~' + cwd.slice(homeDir.length).replace(/\\/g, '/');
    }
    const line1 = `📁 ${BLUE}${BOLD}${dirDisplay}${RESET}`;

    // --- Line 2: 브랜치, 모델, 버전, 모드 ---
    let branch = '';
    if (cwd) {
        try {
            branch = execSync('git --no-optional-locks symbolic-ref --short HEAD', {
                cwd,
                encoding: 'utf8',
                stdio: ['pipe', 'pipe', 'ignore']
            }).trim();
        } catch {}
    }

    const model = data.model?.display_name || '';
    const version = data.version || '';
    const mode = data.output_style?.name || 'default';

    const line2Parts = [];
    if (branch) line2Parts.push(`🌿 ${GREEN}${branch}${RESET}`);
    if (model) line2Parts.push(`🤖 ${CYAN}${model}${RESET}`);
    if (version) line2Parts.push(`🏗 ${DIM}v${version}${RESET}`);
    line2Parts.push(`🎯 ${MAGENTA}${mode}${RESET}`);
    const line2 = line2Parts.join('  ');

    // --- Line 3: 컨텍스트 잔여량 + 프로그레스바 ---
    const ctxRemaining = data.context_window?.remaining_percentage;
    let line3 = '';
    if (ctxRemaining != null) {
        const remaining = Math.round(ctxRemaining);
        const total = 13;
        const filled = Math.round(remaining * total / 100);
        const bar = '='.repeat(filled) + '-'.repeat(total - filled);
        line3 = `🧠 Context Remaining: ${YELLOW}${BOLD}${remaining}%${RESET} ${DIM}[${bar}]${RESET}`;
    }

    // --- Line 4: 비용 + 시간당 비용 + 한도 ---
    const cost = data.cost?.total_cost_usd || 0;
    const durationMs = data.cost?.total_duration_ms || 0;
    const durationH = durationMs / 3600000;
    const costPerH = durationH > 0.01 ? cost / durationH : 0;

    const line4Parts = [];
    line4Parts.push(`🔥 ${RED}${BOLD}$${cost.toFixed(2)}${RESET} ${DIM}($${costPerH.toFixed(2)}/h)${RESET}`);

    function fmtRemaining(resetTs) {
        if (!resetTs) return '';
        const diff = resetTs - Math.floor(Date.now() / 1000);
        if (diff <= 0) return 'now';
        const h = Math.floor(diff / 3600);
        const m = Math.floor((diff % 3600) / 60);
        if (h > 0) return `${h}h${m}m`;
        return `${m}m`;
    }

    const fiveH = data.rate_limits?.five_hour;
    if (fiveH?.used_percentage != null) {
        const r = fmtRemaining(fiveH.resets_at);
        line4Parts.push(`5h:${MAGENTA}${Math.round(fiveH.used_percentage)}%${RESET}${DIM}(${r})${RESET}`);
    }
    const sevenD = data.rate_limits?.seven_day;
    if (sevenD?.used_percentage != null) {
        const r = fmtRemaining(sevenD.resets_at);
        line4Parts.push(`7d:${MAGENTA}${Math.round(sevenD.used_percentage)}%${RESET}${DIM}(${r})${RESET}`);
    }

    const line4 = line4Parts.join('  ');

    // 출력
    const lines = [line1, line2];
    if (line3) lines.push(line3);
    lines.push(line4);
    console.log(lines.join('\n'));
});
```

### 2단계: settings.json에 상태 라인 등록

`~/.claude/settings.json` 파일을 열고 `statusLine` 항목을 추가합니다.

```json
{
  "statusLine": {
    "type": "command",
    "command": "node ~/.claude/statusline.js"
  }
}
```

> 이미 다른 설정이 있다면 기존 내용에 `statusLine` 블록만 추가하면 됩니다.

### 3단계: Claude Code 재시작

설정 후 Claude Code를 재시작하면 하단에 상태 라인이 표시됩니다.

---

## 동작 원리

1. Claude Code가 매 응답 후 `statusline.js`를 실행하고 **stdin으로 JSON 데이터**를 전달합니다.
2. 스크립트는 JSON을 파싱하여 필요한 정보를 추출하고 **stdout으로 출력**합니다.
3. 출력된 텍스트가 Claude Code 하단에 표시됩니다.

### 입력 JSON 주요 필드

```
data.cwd                                 → 현재 작업 디렉토리
data.model.display_name                  → 모델 표시명
data.version                             → Claude Code 버전
data.output_style.name                   → 출력 모드
data.context_window.used_percentage      → 컨텍스트 사용률 (%)
data.context_window.remaining_percentage → 컨텍스트 잔여율 (%)
data.cost.total_cost_usd                 → 세션 누적 비용 (USD)
data.cost.total_duration_ms              → 세션 경과 시간 (ms)
data.rate_limits.five_hour               → 5시간 한도 {used_percentage, resets_at}
data.rate_limits.seven_day               → 7일 한도 {used_percentage, resets_at}
```

---

## 테스트 방법

설치 후 아래 명령으로 동작을 확인할 수 있습니다.

```bash
echo '{"cwd":"/home/user/project","model":{"display_name":"Opus 4.6"},"version":"2.1.81","output_style":{"name":"default"},"context_window":{"remaining_percentage":63},"cost":{"total_cost_usd":4.55,"total_duration_ms":3213600},"rate_limits":{"five_hour":{"used_percentage":7,"resets_at":9999999999},"seven_day":{"used_percentage":6,"resets_at":9999999999}}}' | node ~/.claude/statusline.js
```

---

## 커스터마이징

### 표시 항목 제거

불필요한 항목이 있으면 해당 블록을 삭제하면 됩니다. 예를 들어 비용 정보를 숨기려면 Line 4 관련 코드를 제거합니다.

### 색상 변경

ANSI 색상 코드를 수정하여 원하는 색상을 적용할 수 있습니다.

| 코드 | 색상 |
|------|------|
| `\x1b[31m` | 빨강 |
| `\x1b[32m` | 초록 |
| `\x1b[33m` | 노랑 |
| `\x1b[34m` | 파랑 |
| `\x1b[35m` | 보라 |
| `\x1b[36m` | 청록 |
| `\x1b[1m` | 굵게 |
| `\x1b[2m` | 흐리게 |
| `\x1b[0m` | 초기화 |

### 프로그레스바 길이 변경

`const total = 13;` 값을 조절하면 프로그레스바 길이가 변경됩니다.

---

## 요구 사항

- **Node.js** 16 이상
- **Git** (브랜치 표시용)
- **Claude Code** v2.1.32 이상
