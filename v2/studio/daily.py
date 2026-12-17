"""User-bound local creation permission. Only this process's event loop changes policy."""
import asyncio
import ctypes
import json
import os
import uuid
import winreg

import psutil
import pywintypes
import win32api
import win32con
import win32crypt
import win32security

import core as c

SCOPE = 'rc2-daily-v1'
FEATURES = '文生图、图生图、历史续作、批量、种子、模型与 LoRA、提示词、采样、IPAdapter、姿态控制、蒙版重绘和 Detailer'
EXCLUDES = '不含删除、覆盖母版或正式 LoRA、训练、候选批准、系统变更、对外上传、研发会话或外部自动化。'
CHROME = c.Path('C:/Program Files/Google/Chrome/Application/chrome.exe')


def identity():
    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    try:
        sid = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
    finally:
        token.Close()
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Microsoft\Cryptography') as key:
        machine = winreg.QueryValueEx(key, 'MachineGuid')[0]
    return c.digest(c.canonical([win32security.ConvertSidToStringSid(sid), machine,
        str(c.APP), str(c.WORK), str(c.OUT), '127.0.0.1:18745', SCOPE, FEATURES, EXCLUDES]))


def chrome_peer(peer, local):
    # Fetch metadata cannot authenticate a raw HTTP client. Match the other TCP endpoint too.
    owners = {row.pid for row in psutil.net_connections('tcp')
              if row.laddr == peer and row.raddr == local and row.status == 'ESTABLISHED'}
    c.check(len(owners) == 1 and None not in owners, '无法核对本机 Chrome 连接')
    proc = psutil.Process(owners.pop())
    c.check(c.Path(proc.exe()) == CHROME and proc.username() == psutil.Process().username(),
            '仅接受当前用户的本机 Chrome 生成操作')


def path():
    return c.safe(c.WORK / 'daily-v1.dpapi')


def snapshot():
    binding = identity()
    try:
        raw = path().read_bytes()
    except FileNotFoundError:
        return dict(mode='ask', revision='new', binding=binding)
    try:
        _, plain = win32crypt.CryptUnprotectData(raw, binding.encode(), None, None, 1)
        rec = json.loads(plain)
        if (type(rec) is not dict or rec.get('scope') != SCOPE or rec.get('binding') != binding
                or rec.get('mode') not in ('active', 'ask', 'each')
                or (rec['mode']=='active' and (not c.re.fullmatch('[a-f0-9]{32}',rec['job'])
                    or not c.re.fullmatch('[a-f0-9]{64}',rec['signature'])))
                or str(uuid.UUID(rec['id'])) != rec['id']
                or not c.datetime.datetime.fromisoformat(rec['at']).tzinfo):
            raise ValueError('授权记录格式错误')
        return dict(rec, revision=c.digest(raw))
    except (pywintypes.error, ValueError, KeyError, TypeError, AttributeError):
        return dict(mode='invalid', revision=c.digest(raw), binding=binding)


def status():
    rec = snapshot()
    return dict(mode=rec['mode'], since=rec.get('at') if rec['mode']=='active' else None,
                scope=SCOPE, features=FEATURES, excludes=EXCLUDES)


def unchanged(before):
    c.check(before == snapshot(), '日常授权已改变或失效，本次未提交')


def _store(mode, before, **fields):
    rec = dict(mode=mode, at=c.now(), id=str(uuid.uuid4()), binding=before['binding'], scope=SCOPE, **fields)
    raw = win32crypt.CryptProtectData(c.canonical(rec), 'Studio daily', before['binding'].encode(), None, None, 1)
    target = path()
    tmp = target.with_name(uuid.uuid4().hex+'.tmp')
    c.write(tmp, raw)
    unchanged(before)
    os.replace(tmp, target)
    saved = snapshot()
    c.check(saved['revision'] == c.digest(raw) and saved['mode'] == mode, '授权写入后验证失败')
    return saved


def disable(mode):
    c.check(mode in ('each', 'ask'), '只允许撤销或切换确认方式')
    _store(mode, snapshot())
    return status()


def prompt(data):
    q = data['plan']['settings']
    text = '\n'.join([
        '允许当前 Windows 用户在此 Studio 持续创作，并立即执行下方任务？',
        '今后每次在本机 Chrome 主动点击「生成」即提交当次方案，无需再次弹窗。',
        '重启后仍有效，可在设置中撤销或改为逐次确认。取消将不提交。',
        FEATURES, EXCLUDES, '', '首次任务  '+data['id'], q['checkpoint'],
        f"Seed {q['seed']} · {q['width']} × {q['height']} · {q['batch']} 张",
        '输入  '+(q['source'] or '文生图'), '方案 SHA-256  '+data['signature']])
    return ctypes.windll.user32.MessageBoxW(None, text, 'OC-Agent Studio · 授权持续创作', 0x10000|0x100|0x24) == 6


def allowed(q):
    c.check('test' not in q and q.get('finish') in (None, 'detail'), '日常创作不含研发任务或分块重采样')


async def authorize(data, before, confirm_once):
    allowed(data['plan']['settings'])
    unchanged(before)
    mode = before['mode']
    if mode != 'active':
        if not await asyncio.to_thread(confirm_once if mode == 'each' else prompt, data):
            return None
        unchanged(before)
        if mode != 'each':
            before = _store('active', before, job=data['id'], signature=data['signature'])
    return dict(scope=SCOPE, policy_id=before['id'], revision=before['revision'],
                method={'active':'chrome', 'each':'windows-once'}.get(mode, 'windows-first'))


def recheck(receipt):
    rec = snapshot()
    c.check(receipt['scope'] == SCOPE and rec['mode'] == ('each' if receipt['method']=='windows-once' else 'active')
            and rec['id'] == receipt['policy_id'] and rec['revision'] == receipt['revision'],
            '提交前日常授权已撤销或失效')
