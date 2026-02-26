#!/bin/bash

# 群晖文件下载工作流脚本
# 功能：
# 1. 首次运行时输入网址和密码，获取文件列表并保存到 files_all.list
# 2. 读取 files_all.list，显示待下载文件（排除 files_ignore.list 和 files_downloaded.list 中的文件）
# 3. 用户选择文件后，生成下载命令到 download.sh，并记录到 files_downloaded.list
# 4. 下次运行时自动显示未下载的文件列表

# ========== 配置 ==========
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

FILES_ALL="files_all.list"
FILES_DOWNLOADED="files_downloaded.list"
FILES_IGNORE="files_ignore.list"
DOWNLOAD_SCRIPT="download.sh"
COOKIE_FILE="cookie.txt"

# ========== 函数 ==========

# 检查文件列表是否存在
check_file_list() {
    if [ ! -f "$FILES_ALL" ]; then
        return 1  # 不存在
    fi
    return 0  # 存在
}

# 首次运行：获取网址和密码，生成文件列表
init_file_list() {
    echo "============================================================"
    echo "首次运行，正在初始化..."
    echo "============================================================"
    echo ""
    
    # 提示用户输入分享链接（直接回车则从entry.cgi.txt读取）
    echo "请输入群晖分享链接:"
    echo "（直接回车则从 entry.cgi.txt 读取）"
    read -r SHARE_URL
    
    # 提示用户输入密码（直接回车则从entry.cgi.txt读取）
    echo "请输入分享密码:"
    echo "（直接回车则从 entry.cgi.txt 读取）"
    read -r -s PASSWORD
    echo ""
    
    # 如果用户没有输入，才调用 Python（让它自动读取 entry.cgi.txt）
    if [ -z "$SHARE_URL" ] && [ -z "$PASSWORD" ]; then
        echo "============================================================"
        echo "正在从 entry.cgi.txt 读取..."
        echo "============================================================"
        python3 synology_downloader.py
    elif [ -z "$SHARE_URL" ] || [ -z "$PASSWORD" ]; then
        echo "错误：分享链接和密码必须同时提供，或同时留空从entry.cgi.txt读取"
        exit 1
    else
        echo ""
        echo "============================================================"
        echo "正在获取文件列表..."
        echo "============================================================"
        # 调用 Python 脚本生成文件列表
        python3 synology_downloader.py "$SHARE_URL" "$PASSWORD"
    fi
    
    if [ $? -ne 0 ]; then
        echo "错误：获取文件列表失败"
        exit 1
    fi
    
    # 从 download.sh 提取文件列表到 files_all.list
    echo "正在生成文件列表..."
    
    # 清空文件列表
    > "$FILES_ALL"
    
    # 从 download.sh 提取完整路径（URL中 fsdownload/... 到 ? 之前的部分）
    grep "fsdownload/webapi/file_download.cgi" download.sh | \
        sed 's/.*file_download.cgi\([^?]*\)?.*/\1/' | \
        sed 's/\\$//' > "$FILES_ALL"
    
    if [ ! -s "$FILES_ALL" ]; then
        echo "错误：无法提取文件列表"
        exit 1
    fi
    
    # 同时保存 cookie（如果有）
    if [ -f "cookie.txt" ]; then
        cp cookie.txt "$COOKIE_FILE"
    fi
    
    echo "文件列表已生成: $FILES_ALL"
    echo "共 $(wc -l < "$FILES_ALL") 个文件"
}

# 读取忽略列表
get_ignore_list() {
    local ignore_list=()
    if [ -f "$FILES_IGNORE" ]; then
        while IFS= read -r line; do
            # 跳过空行和注释
            [[ -z "$line" || "$line" =~ ^# ]] && continue
            ignore_list+=("$line")
        done < "$FILES_IGNORE"
    fi
    echo "${ignore_list[@]}"
}

# 检查文件是否在忽略列表中
is_ignored() {
    local filename="$1"
    local ignore_list=($(get_ignore_list))
    
    for ignored in "${ignore_list[@]}"; do
        if [ "$filename" = "$ignored" ]; then
            return 0  # 在忽略列表中
        fi
    done
    return 1  # 不在忽略列表中
}

# 读取已下载列表
get_downloaded_list() {
    local downloaded_list=()
    if [ -f "$FILES_DOWNLOADED" ]; then
        while IFS= read -r line; do
            # 跳过空行和注释
            [[ -z "$line" || "$line" =~ ^# ]] && continue
            downloaded_list+=("$line")
        done < "$FILES_DOWNLOADED"
    fi
    echo "${downloaded_list[@]}"
}

# 检查文件是否已下载
is_downloaded() {
    local filename="$1"
    local downloaded_list=($(get_downloaded_list))
    
    for downloaded in "${downloaded_list[@]}"; do
        if [ "$filename" = "$downloaded" ]; then
            return 0  # 已下载
        fi
    done
    return 1  # 未下载
}

# 获取待下载文件列表
get_pending_list() {
    local pending=()
    
    if [ ! -f "$FILES_ALL" ]; then
        echo "错误：文件列表不存在，请先运行初始化"
        exit 1
    fi
    
    while IFS= read -r line; do
        # 跳过空行和注释
        [[ -z "$line" || "$line" =~ ^# ]] && continue
        
        # 检查是否在忽略列表中
        if is_ignored "$line"; then
            continue
        fi
        
        # 检查是否已下载
        if is_downloaded "$line"; then
            continue
        fi
        
        pending+=("$line")
    done < "$FILES_ALL"
    
    echo "${pending[@]}"
}

# 显示待下载文件列表
show_pending_list() {
    local pending=($(get_pending_list))
    local total=${#pending[@]}
    
    echo "============================================================"
    echo "待下载文件列表（已排除忽略列表和已下载文件）:"
    echo "============================================================"
    
    if [ $total -eq 0 ]; then
        echo "没有待下载的文件"
        echo ""
        echo "提示："
        echo "  - 如果需要下载新文件，可以编辑 $FILES_IGNORE 移除忽略项"
        echo "  - 或者删除 $FILES_DOWNLOADED 中的记录以重新下载"
        return 0
    fi
    
    for i in "${!pending[@]}"; do
        echo "$((i+1)). ${pending[$i]}"
    done
    
    echo "============================================================"
    echo "共计: $total 个文件待下载"
    echo "============================================================"
    
    return $total
}

# 生成下载脚本
generate_download_script() {
    local selected_files=("$@")
    
    # 创建下载脚本
    > "$DOWNLOAD_SCRIPT"
    chmod +x "$DOWNLOAD_SCRIPT"
    
    cat >> "$DOWNLOAD_SCRIPT" << 'HEADER'
#!/bin/bash

# 群晖文件下载脚本
# 此脚本由 download_workflow.sh 自动生成

HEADER

    # 从 download.sh 提取选中文件的下载命令
    for filepath in "${selected_files[@]}"; do
        # 根据URL中的路径匹配（完整路径）
        awk -v filepath="$filepath" '
            /fsdownload\/webapi\/file_download.cgi/ {
                # 检查URL中是否包含此路径
                if (index($0, filepath) > 0) {
                    # 找到对应的wget块，打印从wget开始到output-document的内容
                    print wget_block
                }
            }
            /^wget / {
                wget_block = $0 "\n"
                next
            }
            wget_block {
                wget_block = wget_block $0 "\n"
            }
        ' download.sh >> "$DOWNLOAD_SCRIPT"
        
        echo "" >> "$DOWNLOAD_SCRIPT"
    done
    
    # 添加后台下载参数
    sed -i 's/^wget /wget -b /g' "$DOWNLOAD_SCRIPT"
    sed -i '/--continue \\/d' "$DOWNLOAD_SCRIPT"
    
    echo "下载脚本已生成: $DOWNLOAD_SCRIPT"
}

# 记录已下载文件
record_downloaded() {
    local filename="$1"
    
    # 检查是否已记录
    if is_downloaded "$filename"; then
        return
    fi
    
    # 添加到已下载列表
    echo "$filename" >> "$FILES_DOWNLOADED"
}

# ========== 主流程 ==========

echo ""
echo "============================================================"
echo "       群晖 FileStation 下载工作流"
echo "============================================================"
echo ""

# 检查文件列表是否存在
if ! check_file_list; then
    # 首次运行，初始化文件列表
    init_file_list
    echo ""
fi

# 显示待下载文件列表
show_pending_list
total=$?

if [ $total -eq 0 ]; then
    echo ""
    echo "所有文件已下载完成！"
    exit 0
fi

echo ""
echo "请选择要下载的文件:"
echo "  - 输入文件编号（1-$total）下载单个文件"
echo "  - 输入 'all' 下载所有待下载文件"
echo "  - 输入 'q' 退出"
echo ""

read -r -p "请输入: " choice
echo ""

# 处理用户输入
case "$choice" in
    q|Q)
        echo "已退出"
        exit 0
        ;;
    all|All|ALL)
        # 下载所有待下载文件
        pending=($(get_pending_list))
        selected=("${pending[@]}")
        ;;
    *)
        # 下载单个文件
        if ! [[ "$choice" =~ ^[0-9]+$ ]]; then
            echo "错误：请输入有效的数字"
            exit 1
        fi
        
        if [ "$choice" -lt 1 ] || [ "$choice" -gt $total ]; then
            echo "错误：编号超出范围"
            exit 1
        fi
        
        pending=($(get_pending_list))
        selected=("${pending[$((choice-1))]}")
        ;;
esac

echo "============================================================"
echo "已选择下载: ${selected[*]}"
echo "============================================================"
echo ""

# 生成下载脚本
generate_download_script "${selected[@]}"

# 记录到已下载列表
for file in "${selected[@]}"; do
    record_downloaded "$file"
done

echo ""
echo "============================================================"
echo "下载准备完成！"
echo "============================================================"
echo ""
echo "下一步："
echo "  1. 执行: chmod +x $DOWNLOAD_SCRIPT"
echo "  2. 执行: ./$DOWNLOAD_SCRIPT"
echo "  3. 查看进度: tail -f wget-log"
echo ""
