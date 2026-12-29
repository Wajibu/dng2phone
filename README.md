# DNG 转手机观感 JPG 工具

从 DNG 文件中**无损提取手机已经渲染好的内嵌 JPEG 预览**（通常带 DCI-P3 ICC 色彩配置），同时生成一份兼容 sRGB 的版本。

为什么需要它：Photoshop / Camera Raw 打开 DNG 时会按自己的方式重新渲染 raw，颜色往往和手机相册里看到的不一样。这个工具直接取出手机写入 DNG 的那张预览图，保留手机原生观感，不做二次压缩或调色。

## 下载

不想克隆仓库的话，可以在 [Releases](https://github.com/Wajibu/dng2phone/releases/latest) 下载打包好的 zip。

## 功能

- 读取 DNG 内所有 IFD，找出尺寸最大的 JPEG 压缩预览（`Compression = 7`）。
- 处理 MPO 多帧 JPEG 和 APP2/MPF 索引段，输出兼容性更好的单帧 JPEG。
- 输出两份文件：
  - `*_手机原色_P3.jpg`：直接取出的原始 JPEG 字节（无损），保留原来的 P3/ICC 配置。
  - `*_手机原色_sRGB.jpg`：用 Pillow/ImageCms 按感知意图转换到 sRGB，方便微信、看图软件和网页使用。
- 支持单个文件、多个文件或整个文件夹批量处理。
- 纯本地运行，不联网，不修改原始 DNG。

## 环境

- Windows（也支持其他带 Python 3 的系统）
- Python 3
- [Pillow](https://python-pillow.org/)

安装依赖：

```powershell
pip install -r requirements.txt
```

## 使用方法

### 拖入 bat（Windows）

把 DNG 文件（可多选）或包含 DNG 的文件夹拖到 `拖入DNG转换.bat` 上。结果会生成在源文件旁边。

### 命令行

```powershell
# 处理单个文件
python dng2phone.py "照片.dng"

# 处理文件夹，输出到指定目录
python dng2phone.py "某个文件夹" -o "输出目录"

# 只要 P3 原样版，不生成 sRGB 版
python dng2phone.py "照片.dng" --no-srgb
```

### 输出

在源文件同目录（或 `-o` 指定的目录）生成：

```text
某某_手机原色_P3.jpg      手机原生观感（P3，PS 里继续修图用这个）
某某_手机原色_sRGB.jpg    兼容版（微信 / 普通看图软件用）
```

## 说明与限制

- JPG 的尺寸等于 DNG 里最大那张内嵌预览的尺寸。华为等手机的 DNG 预览通常与 raw 同分辨率，因此不丢尺寸；如果相机只内嵌小预览，取出的 JPG 也会是那个小尺寸。
- 没有内嵌 JPEG 预览的 DNG 会被跳过并给出提示。
- 没有 ICC 配置的预览会按 sRGB 假设处理。
- 只提取预览，不做 raw 解码或 demosaic。

## 仓库文件

| 文件 | 说明 |
| --- | --- |
| `dng2phone.py` | 主程序 |
| `拖入DNG转换.bat` | Windows 拖放入口 |
| `说明.txt` | 原始简短说明 |
| `requirements.txt` | Python 依赖 |
| `LICENSE` | MIT 许可证 |

## 许可

[MIT](LICENSE)
