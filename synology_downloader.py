#!/usr/bin/env python3
"""
群晖 FileStation 分享链接解析器
自动获取 cookie 和 noCache 参数，生成 wget 下载命令
"""

import requests
import re
import json
import urllib.parse
import os
import time
from urllib.parse import urljoin, quote, unquote


class SynologyDownloader:
    def __init__(self, share_url, password):
        self.share_url = share_url
        self.password = password
        self.session = requests.Session()
        self.session.verify = False  # 跳过 SSL 验证

        # 禁用警告
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

        # 解析基础 URL
        parsed = urllib.parse.urlparse(share_url)
        self.base_url = f"{parsed.scheme}://{parsed.netloc}"
        self.sharing_id = parsed.path.split('/')[-1]

        # 设置 headers
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:147.0) Gecko/20100101 Firefox/147.0',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9,zh-TW;q=0.8,zh-HK;q=0.7,en-US;q=0.6,en;q=0.5',
            'Referer': share_url,
        })

        self.cookie = None
        self.nocache = None

    def get_cookie(self):
        """获取 sharing_sid cookie"""
        print(f"[1/3] 正在访问分享链接获取 cookie...")

        try:
            # 更新 headers
            self.session.headers.update({
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/144.0.0.0 Safari/537.36 Edg/144.0.0.0',
                'Accept': '*/*',
                'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
                'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
                'sec-ch-ua': '"Not(A:Brand";v="8", "Chromium";v="144", "Microsoft Edge";v="144"',
                'sec-ch-ua-mobile': '?0',
                'sec-ch-ua-platform': '"Windows"',
                'sec-fetch-dest': 'empty',
                'sec-fetch-mode': 'cors',
                'sec-fetch-site': 'same-origin',
                'Referer': self.share_url,
            })

            # 第一次访问，获取初始 cookie
            response = self.session.get(self.share_url, allow_redirects=True)

            # 检查是否需要密码
            if 'password' in response.text.lower() or 'passwd' in response.text.lower():
                print(f"[2/3] 检测到需要密码验证，正在提交密码...")

                # 使用正确的 API 路径: /sharing/webapi/entry.cgi/SYNO.Core.Sharing.Login
                api_url = f"{self.base_url}/sharing/webapi/entry.cgi/SYNO.Core.Sharing.Login"

                # 使用正确的参数格式: sharing_id 和 password 都需要 URL 编码，且值需要加引号
                import urllib.parse
                data = (
                    f"api=SYNO.Core.Sharing.Login&"
                    f"method=login&"
                    f"version=1&"
                    f"sharing_id=%22{self.sharing_id}%22&"
                    f"password=%22{self.password}%22"
                )

                response = self.session.post(api_url, data=data)

                if response.status_code == 200:
                    result = response.json()
                    if result.get('success'):
                        # 从响应中获取 sharing_sid
                        sharing_sid = result.get('data', {}).get('sharing_sid')
                        if sharing_sid:
                            print(f"[2/3] 密码验证成功！")
                            # 直接使用原来的 session，不创建新的
                            # cookie 已经在 session 中设置好了
                        else:
                            raise Exception("登录成功但未返回 sharing_sid")
                    else:
                        error_msg = result.get('error', {}).get('code', 'unknown')
                        errors = result.get('errors', '')
                        print(f"[错误] 密码验证失败")
                        print(f"错误码: {error_msg}")
                        if errors:
                            print(f"错误信息: {errors}")
                        print(f"\n请确认：")
                        print(f"  1. 分享链接是否正确: {self.share_url}")
                        print(f"  2. 密码是否正确: {self.password}")
                        print(f"  3. 分享链接是否已过期或被撤销")
                        raise Exception(f"密码验证失败，错误码: {error_msg}")
                else:
                    raise Exception(f"密码验证请求失败: {response.status_code}")

            # 获取 cookie
            sharing_sid = None
            for cookie in self.session.cookies:
                if cookie.name == 'sharing_sid':
                    sharing_sid = cookie.value
                    break

            if sharing_sid:
                self.cookie = f"sharing_sid={sharing_sid}"
                print(f"[3/3] Cookie 获取成功: {sharing_sid}")
            else:
                raise Exception("无法获取 sharing_sid cookie")

            return sharing_sid

        except Exception as e:
            raise Exception(f"获取 cookie 失败: {str(e)}")

    def get_file_list(self):
        """获取分享链接中的文件列表"""
        print(f"[4/4] 正在获取文件列表...")

        # 使用 /sharing/ 路径的 API
        api_url = f"{self.base_url}/sharing/webapi/entry.cgi"

        # 默认使用根路径，从分享链接中提取
        folder_path = "/"
        
        # 不同的 additional 参数组合（群晖不同版本可能不同）
        additional_options = [
            # 完整版（较新的 DSM）
            "%5B%22size%22%2C%22owner%22%2C%22time%22%2C%22perm%22%2C%22type%22%2C%22mount_point_type%22%5D",
            # 简化版
            "%5B%22size%22%2C%22owner%22%2C%22time%22%2C%22type%22%5D",
            # 最简版
            "%5B%22size%22%2C%22type%22%5D",
            # 空版本
            "",
        ]
        
        files = None
        last_error = None
        
        for i, additional in enumerate(additional_options):
            if additional:
                additional_param = f"additional={additional}&"
            else:
                additional_param = ""
            
            data = (
                f"api=SYNO.FolderSharing.List&"
                f"method=list&"
                f"version=2&"
                f"offset=0&"
                f"limit=1000&"
                f"sort_by=%22name%22&"
                f"sort_direction=%22ASC%22&"
                f'action=%22enum%22&'
                f"{additional_param}"
                f"filetype=%22all%22&"
                f"folder_path=%22{urllib.parse.quote(folder_path)}%22&"
                f"_sharing_id=%22{self.sharing_id}%22"
            )

            response = self.session.post(api_url, data=data)

            if response.status_code == 200:
                result = response.json()
                if result.get('success'):
                    files = result.get('data', {}).get('files', [])
                    print(f"[4/4] 文件列表获取成功！共找到 {len(files)} 个文件/文件夹")
                    break
                else:
                    last_error = result.get('error', {}).get('code', 'unknown')
                    print(f"[尝试 {i+1}/{len(additional_options)}] additional 参数尝试失败，错误码: {last_error}")
            else:
                last_error = f"HTTP {response.status_code}"
                print(f"[尝试 {i+1}/{len(additional_options)}] 请求失败: {last_error}")
        
        if files is None:
            print(f"[警告] 无法通过 API 获取文件列表")
            print(f"[提示] 如果你知道具体的 additional 参数，可以通过以下步骤获取：")
            print(f"  1. 在浏览器中打开分享链接: {self.share_url}")
            print(f"  2. 输入密码进入文件列表页面")
            print(f"  3. 按 F12 打开开发者工具")
            print(f"  4. 刷新页面，找到 entry.cgi 请求")
            print(f"  5. 查看 Payload 中的 additional 参数值")
            print(f"  6. 将该值 URL 编码后替换代码中的 additional 值")
            print(f"[提示] 但 cookie 已成功获取，可以直接使用 wget 命令下载文件")
            return []

        # 递归获取所有文件
        all_files = []
        directories_to_process = []
        
        # 第一遍：收集根目录的文件和目录
        for file_info in files:
            if file_info.get('isdir'):
                directories_to_process.append(file_info)
            else:
                # 根目录的文件也要添加
                all_files.append(file_info)
        
        print(f"    根目录: {len([f for f in files if not f.get('isdir')])} 个文件, {len([f for f in files if f.get('isdir')])} 个子目录")
        print(f"    开始递归获取子目录...")
        
        # 第二遍：递归获取每个目录中的文件
        processed_dirs = set()  # 避免重复处理同一目录
        while directories_to_process:
            dir_info = directories_to_process.pop(0)
            sub_path = dir_info.get('path')
            
            # 避免重复处理
            if sub_path in processed_dirs:
                continue
            processed_dirs.add(sub_path)
            
            print(f"    处理目录: {sub_path}")
            sub_data = (
                f"api=SYNO.FolderSharing.List&"
                f"method=list&"
                f"version=2&"
                f"offset=0&"
                f"limit=1000&"
                f"sort_by=%22name%22&"
                f"sort_direction=%22ASC%22&"
                f'action=%22enum%22&'
                f"additional=%5B%22size%22%2C%22owner%22%2C%22time%22%2C%22perm%22%2C%22type%22%2C%22mount_point_type%22%5D&"
                f"filetype=%22all%22&"
                f"folder_path=%22{urllib.parse.quote(sub_path)}%22&"
                f"_sharing_id=%22{self.sharing_id}%22"
            )
            sub_response = self.session.post(api_url, data=sub_data)
            if sub_response.status_code == 200:
                sub_result = sub_response.json()
                if sub_result.get('success'):
                    sub_files = sub_result.get('data', {}).get('files', [])
                    sub_file_count = len([f for f in sub_files if not f.get('isdir')])
                    sub_dir_count = len([f for f in sub_files if f.get('isdir')])
                    print(f"      获得 {sub_file_count} 个文件, {sub_dir_count} 个子目录")
                    for sub_file in sub_files:
                        if sub_file.get('isdir'):
                            directories_to_process.append(sub_file)
                        else:
                            all_files.append(sub_file)
                else:
                    print(f"      获取失败: {sub_result.get('error', {}).get('code', 'unknown')}")
            else:
                print(f"      请求失败: HTTP {sub_response.status_code}")
        
        print(f"[4/4] 总计 {len(all_files)} 个文件可下载")
        return all_files
    
    def get_subfolder_files(self, folder_path, params=None):
        """获取子目录的文件列表（递归获取所有层级）"""
        api_url = f"{self.base_url}/sharing/webapi/entry.cgi"
        
        all_files = []
        directories_to_process = [folder_path]
        processed_dirs = set()
        
        while directories_to_process:
            current_path = directories_to_process.pop(0)
            
            # 避免重复处理
            if current_path in processed_dirs:
                continue
            processed_dirs.add(current_path)
            
            # 不同的 additional 参数组合
            additional_options = [
                "%5B%22size%22%2C%22owner%22%2C%22time%22%2C%22perm%22%2C%22type%22%2C%22mount_point_type%22%5D",
                "%5B%22size%22%2C%22owner%22%2C%22time%22%2C%22type%22%5D",
                "%5B%22size%22%2C%22type%22%5D",
                "",
            ]
            
            success = False
            for additional in additional_options:
                if additional:
                    additional_param = f"additional={additional}&"
                else:
                    additional_param = ""
                
                data = (
                    f"api=SYNO.FolderSharing.List&"
                    f"method=list&"
                    f"version=2&"
                    f"offset=0&"
                    f"limit=1000&"
                    f"sort_by=%22name%22&"
                    f"sort_direction=%22ASC%22&"
                    f'action=%22enum%22&'
                    f"{additional_param}"
                    f"filetype=%22all%22&"
                    f"folder_path=%22{urllib.parse.quote(current_path)}%22&"
                    f"_sharing_id=%22{self.sharing_id}%22"
                )
                
                try:
                    response = self.session.post(api_url, data=data)
                    if response.status_code == 200:
                        result = response.json()
                        if result.get('success'):
                            files = result.get('data', {}).get('files', [])
                            success = True
                            # 分类处理文件和目录
                            for f in files:
                                if f.get('isdir'):
                                    # 是目录，继续加入待处理队列
                                    directories_to_process.append(f.get('path'))
                                else:
                                    # 是文件，添加到结果
                                    all_files.append(f)
                            break  # 成功获取，退出 additional 尝试循环
                except Exception as e:
                    continue
            
            if not success:
                print(f"      警告: 获取目录 {current_path} 失败")
        
        return all_files
    
    def generate_download_commands(self, files):
        """生成 wget 下载命令"""
        print(f"\n生成 wget 下载命令...\n")

        commands = []

        if not files:
            print(f"[提示] 文件列表为空，使用示例文件路径生成下载命令")
            print(f"[提示] 如需下载其他文件，请修改脚本中的文件路径\n")
            # 使用示例文件路径（替换为通用占位符）
            files = [{
                'name': 'example_file.txt',
                'path': '/example_folder/example_file.txt',
                'isdir': False
            }]

        # 定义不需要下载的文件（根据需要修改此列表）
        # 默认留空，由用户通过 files_ignore.list 控制
        skip_files = []

        for i, file_info in enumerate(files):
            if file_info.get('isdir'):
                print(f"跳过目录: {file_info.get('name')}")
                continue

            name = file_info.get('name')

            # 检查是否在跳过列表中
            if name in skip_files:
                print(f"跳过（已下载或不需要）: {name}")
                continue

            # 为每个文件重新获取 cookie
            if i > 0:  # 第一个文件使用已有的 cookie，后续文件重新获取
                print(f"  [进度] 获取新 cookie ({i+1}/{len(files)})...")
                api_url = f"{self.base_url}/sharing/webapi/entry.cgi/SYNO.Core.Sharing.Login"
                data = (
                    f"api=SYNO.Core.Sharing.Login&"
                    f"method=login&"
                    f"version=1&"
                    f"sharing_id=%22{self.sharing_id}%22&"
                    f"password=%22{self.password}%22"
                )
                response = self.session.post(api_url, data=data)
                if response.status_code == 200:
                    result = response.json()
                    if result.get('success'):
                        sharing_sid = result.get('data', {}).get('sharing_sid')
                        if sharing_sid:
                            # 更新 self.cookie 即可，session 中的 cookie 会自动更新
                            self.cookie = f"sharing_sid={sharing_sid}"
                            print(f"  [成功] 新 cookie: {sharing_sid}")
                        else:
                            print(f"  [警告] 重新获取 cookie 失败，使用旧 cookie")
                    else:
                        print(f"  [警告] 重新获取 cookie 失败，使用旧 cookie")
                else:
                    print(f"  [警告] 重新获取 cookie 失败，使用旧 cookie")

            name = file_info.get('name')
            path = file_info.get('path')
            
            # 获取文件的目录部分（去掉文件名）
            dir_part = os.path.dirname(path)
            # 获取文件名
            file_name = os.path.basename(path)
            
            # 脚本所在目录作为根目录
            script_dir = os.getcwd()
            
            print(f"    文件: {path}")
            print(f"    目录: {dir_part}, 文件名: {file_name}")

            # 构造 dlink 参数
            dlink = path.encode('utf-8').hex()
            dlink_encoded = quote(dlink)

            # 为每个文件生成新的 noCache (当前时间戳)
            no_cache = str(int(time.time() * 1000))

            # 构造下载 URL
            download_url = (
                f"{self.base_url}/fsdownload/webapi/file_download.cgi{path}?"
                f"dlink=%22{dlink_encoded}%22&"
                f"noCache={no_cache}&"
                f"_sharing_id=%22{self.sharing_id}%22&"
                f"api=SYNO.FolderSharing.Download&version=2&method=download&mode=download&stdhtml=false"
            )

            # 生成 wget 命令（使用 -b 后台模式）
            # 使用 -O 指定完整输出路径，保留目录结构
            output_path = os.path.join(script_dir, dir_part.lstrip('/'), file_name)
            # 获取需要创建的目录
            output_dir = os.path.dirname(output_path)
            
            wget_cmd = f'''mkdir -p "{output_dir}" && wget -b \\
  --header "Host: {urllib.parse.urlparse(self.base_url).netloc}" \\
  --user-agent "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:147.0) Gecko/20100101 Firefox/147.0" \\
  --header "Accept: text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8" \\
  --header "Accept-Language: zh-CN,zh;q=0.9,zh-TW;q=0.8,zh-HK;q=0.7,en-US;q=0.6,en;q=0.5" \\
  --referer "{self.share_url}" \\
  --header "Cookie: {self.cookie}" \\
  --header "Upgrade-Insecure-Requests: 1" \\
  --header "Sec-Fetch-Dest: iframe" \\
  --header "Sec-Fetch-Mode: navigate" \\
  --header "Sec-Fetch-Site: same-origin" \\
  --tries=3 \\
  --timeout=30 \\
  --waitretry=10 \\
  --progress=bar:force \\
  "{download_url}" \\
  -O "{output_path}"'''

            commands.append(wget_cmd)
            print(f"  [完成] {path} → {output_path} (noCache: {no_cache})")

        return commands

    def run(self):
        """执行完整的下载流程"""
        # 已废弃，逻辑移至 main 函数
        pass


def parse_entry_cgi_file(filename='entry.cgi.txt'):
    """从 entry.cgi.txt 解析文件列表和参数
    
    文件格式：
    #Sharing_url:
    URL:https://example.synology.me:5000/sharing/xxxxx
    #Password:
    Password:xxxxx
    #Response:
    {...JSON响应...}
    #Response:
    {...另一个目录的JSON响应...}
    
    或者包含 Fetch（可以从中提取 folder_path 用于递归请求）：
    #Response:
    {...JSON响应...}
    #Fetch:
    fetch("...", { body: "..." });
    """
    import re
    import json
    
    try:
        with open(filename, 'r', encoding='utf-8') as f:
            content = f.read()
    except FileNotFoundError:
        return None, None, None, None, None
    
    # 提取分享链接和密码
    share_url = None
    password = None
    
    # 使用 re.DOTALL 支持换行
    url_match = re.search(r'#Sharing_url:.*?URL:(\S+)', content, re.DOTALL)
    if url_match:
        share_url = url_match.group(1)
    
    pwd_match = re.search(r'#Password:.*?Password:(\S+)', content, re.DOTALL)
    if pwd_match:
        password = pwd_match.group(1)
    
    if share_url and password:
        print(f"[信息] 已从 {filename} 读取到分享链接和密码")
    
    # 提取所有 Response 部分（可能有多个，每个对应一个目录）
    # 使用更可靠的方法：找到 #Response: 后到下一个 # 之间的内容
    all_files = []
    folder_paths = set()
    
    # 找到所有 #Response: 的位置
    response_starts = [m.start() for m in re.finditer(r'#Response:', content)]
    
    for i, start in enumerate(response_starts):
        # 找到下一个 # 或文件结尾
        next_marker = re.search(r'\n#', content[start+1:])
        if next_marker:
            json_str = content[start+len('#Response:'):start+1+next_marker.start()]
        else:
            json_str = content[start+len('#Response:'):]
        
        # 去除可能的 ``` 包裹
        json_str = json_str.strip().strip('`').strip()
        
        if not json_str:
            continue
            
        try:
            response_json = json.loads(json_str)
        except json.JSONDecodeError:
            continue
        
        if not response_json.get('success'):
            continue
            
        files = response_json.get('data', {}).get('files', [])
        for f in files:
            if not f.get('isdir'):  # 只添加文件，不添加目录
                all_files.append(f)
            else:
                # 记录子目录路径，用于后续递归
                folder_paths.add(f.get('path'))
    
    # 提取 Fetch 部分获取请求参数（用于后续递归请求）
    # 支持有或无 ``` 包裹
    fetch_start = content.find('#Fetch:')
    params = {}
    if fetch_start >= 0:
        rest = content[fetch_start + len('#Fetch:'):]
        body_match = re.search(r'"body":\s*"([^"]+)"', rest)
        if body_match:
            body = body_match.group(1)
            for pair in body.split('&'):
                if '=' in pair:
                    key, value = pair.split('=', 1)
                    params[urllib.parse.unquote(key)] = urllib.parse.unquote(value)
            print(f"[信息] 已从 Fetch 解析请求参数")
            print(f"[信息] 发现 {len(folder_paths)} 个子目录需要递归获取")
    else:
        print(f"[提示] 未找到 Fetch 部分，将只解析当前 Response")
    
    return all_files, params, list(folder_paths), share_url, password


def main():
    """主函数"""
    import sys
    
    # 检查是否有 entry.cgi.txt 文件
    entry_file = 'entry.cgi.txt'
    if os.path.exists(entry_file):
        print(f"检测到 {entry_file}，正在解析...")
        result = parse_entry_cgi_file(entry_file)
        if result is None:
            return False
        
        files, params, folder_paths, entry_url, entry_pwd = result
        if files is None:
            return False
            
        print(f"成功从 {entry_file} 解析到 {len(files)} 个文件")
        
        # 优先使用命令行参数，否则使用 entry.cgi.txt 中的值
        share_url = None
        password = None
        if len(sys.argv) > 1:
            share_url = sys.argv[1]
        if len(sys.argv) > 2:
            password = sys.argv[2]
        
        # 如果命令行没有提供，使用 entry.cgi.txt 中解析的
        if not share_url:
            share_url = entry_url
        if not password:
            password = entry_pwd
        
        # 如果还是没有，才提示用户输入
        if not share_url:
            share_url = input("请输入分享链接: ").strip()
        if not password:
            password = input("请输入分享密码: ").strip()
        
        if not share_url or not password:
            print("错误：需要分享链接和密码")
            return False
        
        # 从分享链接提取信息
        parsed = urllib.parse.urlparse(share_url)
        sharing_id = parsed.path.split('/')[-1]
        base_url = f"{parsed.scheme}://{parsed.netloc}"
        
        print(f"\n[信息] 分享链接: {share_url}")
        print(f"[信息] sharing_id: {sharing_id}")
        print(f"[信息] base_url: {base_url}")
        
        # 创建下载器并登录获取 cookie
        downloader = SynologyDownloader(share_url, password)
        try:
            downloader.get_cookie()
        except Exception as e:
            print(f"\n获取 cookie 失败: {e}")
            print("无法生成下载命令")
            return False
        
        # 如果有子目录，尝试递归获取
        all_files = files.copy()
        if folder_paths:
            print(f"\n[信息] 正在递归获取子目录文件...")
            print(f"[信息] 发现 {len(folder_paths)} 个子目录")
            for folder_path in folder_paths:
                print(f"  获取目录: {folder_path}")
                sub_files = downloader.get_subfolder_files(folder_path, params)
                if sub_files:
                    all_files.extend(sub_files)
                    print(f"    获得 {len(sub_files)} 个文件")
                else:
                    print(f"    获取失败或目录为空")
        
        # 去重（根据 path）
        seen = set()
        unique_files = []
        for f in all_files:
            if f.get('path') not in seen:
                seen.add(f.get('path'))
                unique_files.append(f)
        all_files = unique_files
        
        print(f"\n[信息] 总计 {len(all_files)} 个文件")
        
        # 显示文件列表（带完整路径）
        print(f"\n{'='*60}")
        print(f"文件列表:")
        print(f"{'='*60}")
        for i, file_info in enumerate(all_files, 1):
            size = file_info.get('additional', {}).get('size', 0)
            path = file_info.get('path', '')
            print(f"{i}. {path} ({size} bytes)")
        
        # 生成下载命令
        print(f"\n{'='*60}")
        print(f"正在生成下载命令...")
        print(f"{'='*60}")
        
        commands = downloader.generate_download_commands(all_files)
        
        # 输出命令到文件
        output_file = 'download.sh'
        with open(output_file, 'w', encoding='utf-8') as f:
            f.write('#!/bin/bash\n\n')
            f.write('# 群晖 FileStation 下载脚本\n')
            f.write('# 此脚本由 synology_downloader.py 自动生成\n\n')
            for cmd in commands:
                f.write(f'{cmd}\n\n')
        
        print(f"已生成 {len(commands)} 个下载命令")
        print(f"命令已保存到: {output_file}")
        
        # 生成 files_all.list（使用完整路径）
        files_all = 'files_all.list'
        with open(files_all, 'w', encoding='utf-8') as f:
            for file_info in all_files:
                f.write(file_info.get('path') + '\n')
        print(f"文件列表已保存到: {files_all}")
        
        return True
    
    # 交互式获取分享链接和密码（不使用 entry.cgi.txt）
    print(f"群晖 FileStation 分享链接解析器")
    print(f"{'='*60}")
    
    # 获取分享链接
    if len(sys.argv) > 1:
        share_url = sys.argv[1]
        print(f"使用命令行提供的分享链接: {share_url}")
    else:
        share_url = input("请输入分享链接: ").strip()
    
    if not share_url:
        print("错误：分享链接不能为空")
        return False
    
    # 获取密码
    if len(sys.argv) > 2:
        password = sys.argv[2]
        print(f"使用命令行提供的密码")
    else:
        password = input("请输入分享密码: ").strip()
    
    if not password:
        print("错误：密码不能为空")
        return False
    
    print(f"{'='*60}\n")

    # 检查是否手动提供了 cookie
    manual_cookie = None
    if len(sys.argv) > 3:
        manual_cookie = sys.argv[3]
        print(f"使用手动提供的 cookie: {manual_cookie}\n")

    # 创建下载器并运行
    downloader = SynologyDownloader(share_url, password)

    # 如果提供了手动 cookie，直接使用
    if manual_cookie:
        downloader.cookie = manual_cookie
        print(f"跳过 cookie 获取，使用手动提供的 cookie")
    else:
        try:
            downloader.get_cookie()
        except Exception as e:
            print(f"\n{'='*60}")
            print(f"自动获取 cookie 失败！")
            print(f"{'='*60}")
            print(f"\n请按以下步骤手动获取 cookie：")
            print(f"1. 在浏览器中打开分享链接: {share_url}")
            print(f"2. 输入密码并进入文件列表页面")
            print(f"3. 按 F12 打开开发者工具")
            print(f"4. 切换到 Network（网络）标签")
            print(f"5. 刷新页面，找到任意请求")
            print(f"6. 在请求头中找到 'Cookie' 字段")
            print(f"7. 复制 sharing_sid=xxx 的完整值")
            print(f"\n然后重新运行脚本并传入 cookie：")
            print(f"  python3 synology_downloader.py 'sharing_sid=YOUR_COOKIE'")
            print(f"{'='*60}\n")
            return False

    # 保存 cookie 到文件
    cookie_file = 'cookie.txt'
    with open(cookie_file, 'w', encoding='utf-8') as f:
        f.write(downloader.cookie)
    print(f"Cookie 已保存到: {cookie_file}")
    try:
        files = downloader.get_file_list()

        # 显示文件列表
        print(f"\n{'='*60}")
        print(f"文件列表:")
        print(f"{'='*60}")
        for i, file_info in enumerate(files, 1):
            file_type = "目录" if file_info.get('isdir') else "文件"
            size = file_info.get('additional', {}).get('size', 0)
            print(f"{i}. [{file_type}] {file_info.get('name')} ({size} bytes)")

        # 生成下载命令
        commands = downloader.generate_download_commands(files)

        # 输出命令到文件
        output_file = 'download.sh'
        with open(output_file, 'w', encoding='utf-8') as f:
            f.write('#!/bin/bash\n\n')
            f.write('# 群晖 FileStation 下载脚本\n')
            f.write('# 此脚本由 synology_downloader.py 自动生成\n\n')
            for cmd in commands:
                f.write(f'{cmd}\n\n')

        print(f"\n{'='*60}")
        print(f"成功！")
        print(f"{'='*60}")
        print(f"Cookie: {downloader.cookie}")
        print(f"\n已生成 {len(commands)} 个下载命令")
        print(f"命令已保存到: {output_file}")
        print(f"\n执行方式:")
        print(f"  chmod +x {output_file}")
        print(f"  ./{output_file}")

    except Exception as e:
        print(f"\n错误: {str(e)}")
        return False

    return True


if __name__ == "__main__":
    main()
