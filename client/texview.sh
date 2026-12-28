#!/usr/bin/env bash
# macOS Bash 3.2 and Linux. The configuration is data, never sourced as shell code.
set -u
umask 077
config_dir=${XDG_CONFIG_HOME:-"$HOME/.config"}/texview
config="$config_dir/connection"
child=""
pipe_dir=""

fail() {
    printf '\ntexview · %s\n' "$*" >&2
    if [[ -t 0 ]]; then read -r -p "按回车关闭窗口…" _ || true; fi
    exit 1
}
close_tunnel() {
    if [[ -n "$child" ]]; then
        # Only the foreground OpenSSH job owned by this launcher.
        if jobs -pr | grep -qx "$child"; then kill -TERM "$child" 2>/dev/null || true; fi
        wait "$child" 2>/dev/null || true
        child=""
    fi
}
cleanup() {
    close_tunnel
    if [[ -n "$pipe_dir" ]]; then
        rm -f "$pipe_dir/ready"
        rmdir "$pipe_dir" 2>/dev/null || true
    fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM HUP
valid_port() {
    [[ "$1" =~ ^[1-9][0-9]{0,4}$ ]] && (( $1 <= 65535 ))
}
check_settings() {
    [[ "$target" =~ ^[a-zA-Z0-9_][a-zA-Z0-9_.@:-]*$ ]] || fail "请使用 user@host 或 ~/.ssh/config 中的别名。"
    valid_port "$remote_port" && valid_port "$local_port" || fail "端口范围为 1 到 65535。"
    case "$script" in /*|'~/'*) ;; *) fail "远端脚本路径应以 / 或 ~/ 开头。" ;; esac
    case "$script" in *"'"*|*$'\r'*|*$'\n'*) fail "路径不能包含单引号或换行。" ;; esac
}
command -v ssh >/dev/null || fail "请先启用系统 OpenSSH 客户端。"
if [[ ! -f "$config" || "${1:-}" == "--setup" ]]; then
    printf '%s\n' "首次设置 · 只保存连接信息，SSH 认证由系统处理。"
    read -r -p "SSH 用户与主机或别名: " target || exit 1
    read -r -p "远端 texview 端口 [8766]: " remote_port || exit 1
    remote_port=${remote_port:-8766}
    read -r -p "本地端口 [$remote_port]: " local_port || exit 1
    local_port=${local_port:-$remote_port}
    read -r -p "远端脚本 [~/.agents/skills/texview/scripts/texview.py]: " script || exit 1
    script=${script:-'~/.agents/skills/texview/scripts/texview.py'}
    check_settings
    mkdir -p "$config_dir" || fail "不能创建客户端配置目录。"
    printf '%s\n' "$target" "$remote_port" "$local_port" "$script" > "$config" || fail "无法保存设置。"
else
    {
        IFS= read -r target && IFS= read -r remote_port &&
        IFS= read -r local_port && IFS= read -r script
    } < "$config" || fail "连接配置无效，请用 --setup 重新设置。"
    check_settings
fi

if [[ "$script" == '~/'* ]]; then
    remote_file="~/'${script:2}'"
else
    remote_file="'$script'"
fi
remote_cmd="exec python3 -B $remote_file open --port $remote_port --ssh-session"
address="http://127.0.0.1:$local_port/"
forward="127.0.0.1:$local_port:127.0.0.1:$remote_port"
check_instance() {
    local header found=1
    exec 9<>"/dev/tcp/127.0.0.1/$local_port" || return 1
    printf 'HEAD /api/state HTTP/1.1\r\nHost: 127.0.0.1:%s\r\nConnection: close\r\n\r\n' "$local_port" >&9
    while IFS= read -r -t 5 header <&9; do
        [[ "$header" == $'\r' ]] && break
        [[ "$header" == "X-Texview-Instance: $1"$'\r' ]] && found=0
    done
    exec 9>&-
    return "$found"
}
open_link() {
    if [[ "$OSTYPE" == darwin* ]]; then
        open "$1"
    elif command -v xdg-open >/dev/null; then
        xdg-open "$1" >/dev/null 2>&1 &
    else
        printf '请在本机浏览器中打开这个一次性链接\n%s\n' "$1"
    fi
}
pipe_dir=$(mktemp -d "${TMPDIR:-/tmp}/texview.XXXXXXXX") || fail "无法创建通道。"
mkfifo "$pipe_dir/ready" || fail "无法创建本地通信管道。"
exec 3<&0
for attempt in 0 1 2 3; do
    if (( attempt )); then
        printf '连接中断。第 %s 次重连…\n' "$attempt"
        sleep $((attempt * 2))
    fi
    printf '连接 %s · %s\n' "$target" "$address"
    # stdout is a private FIFO carrying only the short-lived login ticket.
    ssh -T -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 \
        -o ServerAliveCountMax=3 -o ConnectTimeout=12 -o ControlPath=none \
        -o ForwardAgent=no -o ForwardX11=no -o ForkAfterAuthentication=no \
        -L "$forward" "$target" "$remote_cmd" <&3 3<&- > "$pipe_dir/ready" &
    child=$!
    ready=0
    while IFS=' ' read -r -t 150 marker identity ticket rest; do
        [[ "$marker" == TEXVIEW1 ]] || continue
        [[ "$identity" =~ ^[0-9a-f]{32}$ && "$ticket" =~ ^[A-Za-z0-9_-]{32}$ && -z "$rest" ]] || break
        if ! check_instance "$identity"; then
            close_tunnel
            fail "隧道没有到达预期的 texview。请确认远端服务可从 127.0.0.1 访问。"
        fi
        printf '已连接 · %s\n保持窗口打开，按 Ctrl+C 结束隧道。请勿在此窗口输入命令。\n' "$address"
        open_link "${address}?ticket=$ticket"
        unset ticket
        ready=1
        break
    done < "$pipe_dir/ready"
    if (( !ready )); then
        close_tunnel
        if (( !attempt )); then
            fail "未收到票据。请检查主机指纹、登录权限、远端脚本和服务端口。本地端口被占用时请用 --setup 更换。"
        fi
        continue
    fi
    wait "$child"; rc=$?
    child=""
    if (( rc == 0 )); then exit 0; fi
done
fail "重连未成功。请检查远端服务和网络。"
