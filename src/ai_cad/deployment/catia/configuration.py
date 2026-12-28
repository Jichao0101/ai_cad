import os
from pathlib import Path
from urllib.parse import urlparse

def plugin_environment(settings):
    """继承所选安装的唯一CATEnv及其设置；手动覆盖保留，不扫描其他CATIA安装。"""
    result = dict(settings)
    catia = Path(settings['catia']).resolve(strict=True)
    if (catia/'win_b64/code/bin/CATSTART.exe').is_file(): catia /= 'win_b64'
    def read_env(path):
        return dict(line.split('=', 1) for line in path.read_text(encoding='utf-8-sig').splitlines()
                    if '=' in line and not line.lstrip().startswith('#'))
    if not result.get('base_env'):
        directories = {Path(os.environ.get('PROGRAMDATA', 'C:/ProgramData'))/'DassaultSystems/CATEnv',
                       Path(catia.anchor)/'ProgramData/DassaultSystems/CATEnv', catia.parent/'CATEnv'}
        matches = []
        for directory in sorted(directories):
            for path in sorted(directory.glob('CATIA*.txt')):
                env = read_env(path)
                locations = env.get('CATInstallPath', '').split(';')
                if any(value and Path(os.path.expandvars(value)).resolve() == catia for value in locations):
                    matches.append(path)
        if len(matches) != 1:
            raise ValueError('无法唯一确定所选CATIA的CATEnv，请在高级选项指定正常V5的CATEnv文件')
        result['base_env'] = str(matches[0])
    env = read_env(Path(result['base_env']))
    if not result.get('settings_source'):
        value = env.get('CATUserSettingPath', '')
        for token, variable in [('CSIDL_APPDATA','APPDATA'), ('CSIDL_LOCAL_APPDATA','LOCALAPPDATA')]:
            if value.startswith(token): value = os.environ.get(variable, '') + value[len(token):]
        value = os.path.expandvars(value)
        path = Path(value)
        if not value or ';' in value or not path.is_absolute() or not path.is_dir():
            raise ValueError('CATEnv中的设置目录无法使用，请在高级选项指定正常V5的CATSettings目录')
        result['settings_source'] = str(path)
    return result


def prepare(root, session, settings, key, *, installing=True):
    """只生成非敏感配置与子进程环境；凭据不落盘或进入命令行。"""
    root = Path(root).resolve(strict=True)
    if settings['mode'] not in {'local','cloud'}:raise ValueError('请选择本地或开发公网模式')
    catia = Path(settings['catia']).resolve(strict=True)
    if (catia/'win_b64/code/bin/CATSTART.exe').is_file(): catia /= 'win_b64'
    if not (catia/'code/bin/CATSTART.exe').is_file(): raise ValueError('请选择包含win_b64的CATIA目录或win_b64目录')
    address = urlparse(settings['endpoint'])
    if not address.hostname or address.username or address.password or address.query or address.fragment:
        raise ValueError('模型Base URL格式不正确')
    local = address.hostname in {'localhost', '127.0.0.1', '::1'}
    if address.scheme not in {'http','https'} or (not local and (settings['mode'] != 'cloud' or address.scheme != 'https')):
        raise ValueError('本地模式只使用回环地址；公网模式须明确选择并使用HTTPS')
    if local and settings['mode']=='cloud':
        raise ValueError('回环地址请选择本地模型。开发公网模型请填写对应的 HTTPS 地址。')
    if settings['mode']=='cloud' and not settings['model'].strip():
        raise ValueError('请填写模型名称')
    runtime = root/'native/win_b64'
    native = runtime.exists()
    if native:
        required=('code/bin/AiCadClient.dll','code/bin/AiCadNativeRead.dll','code/bin/AiCadNativeCommands.dll',
                  'code/dictionary/AICADClient.dico','resources/msgcatalog/AiCadHeader.CATRsc',
                  'resources/msgcatalog/AiCadHeader.CATNls','resources/msgcatalog/AiCadAddin.CATNls',
                  'resources/graphic/icons/normal/I_AiCadSteeringWheel.bmp')
        if any(not (runtime/name).is_file() for name in required):
            raise ValueError('插件文件不完整。')
    else:
        raise ValueError('未找到插件文件。')
    session.mkdir(parents=True, exist_ok=False)
    return dict(runtime=runtime,catia=catia,native=True)
