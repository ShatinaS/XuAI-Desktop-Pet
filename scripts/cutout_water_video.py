import argparse
import os
import shutil
import subprocess
import cv2
import numpy as np
from pathlib import Path
from typing import Optional
from PIL import Image


def check_dependencies() -> bool:
    """检查并提示安装依赖"""
    try:
        from rembg import remove, new_session
        return True
    except ImportError:
        print("✗ 缺少 rembg 库，请运行以下命令安装：")
        print("  pip install rembg[gpu] onnxruntime-gpu")
        print("  或 CPU 版本：pip install rembg onnxruntime")
        return False


def cutout_video_ffmpeg(
    input_path: str,
    output_path: str,
    model: str = 'u2net',
    output_format: str = 'webm'
) -> bool:
    """
    抠取视频人物，输出带透明通道的视频

    Args:
        input_path: 输入视频路径
        output_path: 输出视频路径
        model: rembg模型名称 (u2net, u2netp, u2net_human_seg, silueta, isnet-general-use)
        output_format: 输出格式 (webm, mov, png_sequence)

    Returns:
        是否成功
    """
    from rembg import remove, new_session

    cap = cv2.VideoCapture(input_path)
    if not cap.isOpened():
        print(f"✗ 无法打开视频: {input_path}")
        return False

    fps = int(cap.get(cv2.CAP_PROP_FPS)) or 30
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    output_dir = Path(output_path).parent
    temp_dir = output_dir / "temp_frames"
    temp_dir.mkdir(parents=True, exist_ok=True)

    print(f"视频信息: {width}x{height}, {fps}FPS, 共 {total_frames} 帧")
    print(f"使用模型: {model}")
    print(f"临时帧目录: {temp_dir}")
    print("正在加载模型...")

    session = new_session(model)

    print("开始抠图处理...")
    frame_count = 0
    save_failed = 0

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        frame_count += 1

        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        pil_frame = Image.fromarray(rgb_frame)

        result = remove(pil_frame, session=session)
        result_array = np.array(result)

        bgra_frame = cv2.cvtColor(result_array, cv2.COLOR_RGBA2BGRA)

        frame_path = temp_dir / f"frame_{frame_count:06d}.png"
        
        # 使用imencode处理中文路径
        success, encoded = cv2.imencode('.png', bgra_frame)
        if success:
            encoded.tofile(str(frame_path))
        else:
            save_failed += 1
            if save_failed <= 3:
                print(f"⚠ 帧保存失败: {frame_path}")

        if frame_count % 10 == 0 or frame_count == total_frames:
            percent = frame_count * 100 // total_frames if total_frames > 0 else 0
            print(f"进度: {frame_count}/{total_frames} ({percent}%)")

    cap.release()

    if save_failed > 0:
        print(f"⚠ 共有 {save_failed} 帧保存失败")

    if frame_count == 0:
        print("✗ 未处理任何帧")
        shutil.rmtree(temp_dir, ignore_errors=True)
        return False

    print(f"\n已处理 {frame_count} 帧，正在合成视频...")

    if output_format == 'png_sequence':
        final_output = output_dir / (Path(output_path).stem + "_frames")
        final_output.mkdir(parents=True, exist_ok=True)
        for png_file in temp_dir.glob("*.png"):
            shutil.move(str(png_file), str(final_output / png_file.name))
        shutil.rmtree(temp_dir, ignore_errors=True)
        print(f"✓ PNG序列已保存到: {final_output}")
        return True

    if output_format == 'webm':
        cmd = [
            'ffmpeg',
            '-framerate', str(fps),
            '-start_number', '1',
            '-i', str(temp_dir / 'frame_%06d.png'),
            '-c:v', 'libvpx-vp9',
            '-pix_fmt', 'yuva420p',
            '-b:v', '2M',
            '-auto-alt-ref', '0',
            '-y',
            output_path
        ]
    elif output_format == 'mov':
        cmd = [
            'ffmpeg',
            '-framerate', str(fps),
            '-start_number', '1',
            '-i', str(temp_dir / 'frame_%06d.png'),
            '-c:v', 'prores_ks',
            '-profile:v', '4444',
            '-pix_fmt', 'yuva444p10le',
            '-y',
            output_path
        ]
    else:
        print(f"✗ 不支持的输出格式: {output_format}")
        shutil.rmtree(temp_dir, ignore_errors=True)
        return False

    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True, encoding='utf-8', errors='ignore')
        print(f"✓ 视频抠图完成: {output_path}")

        shutil.rmtree(temp_dir, ignore_errors=True)
        print("✓ 临时文件已清理")

        return True
    except subprocess.CalledProcessError as e:
        print(f"✗ FFmpeg合成失败: {e.stderr}")
        print(f"  临时帧保留在: {temp_dir}")
        return False
    except FileNotFoundError:
        print("✗ 未找到FFmpeg，请确保已安装并添加到PATH")
        return False


def get_video_info(video_path: str) -> Optional[dict]:
    """获取视频信息"""
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return None

    info = {
        'width': int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
        'height': int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
        'fps': int(cap.get(cv2.CAP_PROP_FPS)),
        'total_frames': int(cap.get(cv2.CAP_PROP_FRAME_COUNT)),
        'duration': int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) / max(cap.get(cv2.CAP_PROP_FPS), 1)
    }
    cap.release()
    return info


def preview_frame(video_path: str, output_path: str, timestamp: float = 0, model: str = 'u2net'):
    """
    提取视频帧并抠图预览

    Args:
        video_path: 输入视频路径
        output_path: 输出图片路径
        timestamp: 时间戳（秒）
        model: rembg模型名称
    """
    from rembg import remove, new_session

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        print(f"✗ 无法打开视频: {video_path}")
        return

    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    frame_number = int(timestamp * fps)
    cap.set(cv2.CAP_PROP_POS_FRAMES, frame_number)

    ret, frame = cap.read()
    cap.release()

    if not ret:
        print("✗ 无法读取帧")
        return

    print(f"正在使用 {model} 模型抠图预览...")
    session = new_session(model)

    rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    pil_frame = Image.fromarray(rgb_frame)
    result = remove(pil_frame, session=session)
    result_array = np.array(result)

    bgra_frame = cv2.cvtColor(result_array, cv2.COLOR_RGBA2BGRA)
    cv2.imwrite(output_path, bgra_frame)

    print(f"✓ 抠图预览已保存到: {output_path}")
    print(f"  原始尺寸: {frame.shape[1]}x{frame.shape[0]}")
    print("  请使用支持透明通道的图片查看器打开预览效果")


def main():
    parser = argparse.ArgumentParser(
        description='视频人物抠图工具 - 提取人物并生成透明背景视频',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用示例:
  1. 预览抠图效果:
     python cutout_water_video.py preview input.mp4 --time 5
  
  2. 抠取视频人物（输出WebM透明视频）:
     python cutout_water_video.py cutout input.mp4
  
  3. 使用不同模型抠图:
     python cutout_water_video.py cutout input.mp4 --model u2net_human_seg
  
    # 预览效果
    python cutout_water_video.py preview input.mp4 --model isnet-anime
    
    # 抠取视频
    python cutout_water_video.py cutout input.mp4 --model isnet-anime

    python cutout_water_video.py cutout "E:\剪辑\素材\真寻\真寻傲娇.mp4" --model isnet-anime --format png_sequence

  
  4. 输出MOV格式（ProRes 4444带Alpha）:
     python cutout_water_video.py cutout input.mp4 --format mov
  
  5. 输出PNG序列帧:
     python cutout_water_video.py cutout input.mp4 --format png_sequence
  
  6. 查看视频信息:
     python cutout_water_video.py info input.mp4

可用模型:
  u2net           - 通用模型（默认）
  u2netp          - 轻量版，速度更快
  u2net_human_seg - 人像分割专用
  silueta         - 人像轮廓优化
  isnet-general-use - ISNet通用模型
        """
    )

    subparsers = parser.add_subparsers(dest='command', help='子命令')

    preview_parser = subparsers.add_parser('preview', help='预览抠图效果')
    preview_parser.add_argument('input', help='输入视频路径')
    preview_parser.add_argument('--time', type=float, default=0, help='提取的时间点（秒）')
    preview_parser.add_argument('--model', default='u2net', help='rembg模型名称')
    preview_parser.add_argument('--output', default='preview_cutout.png', help='输出图片路径')

    cutout_parser = subparsers.add_parser('cutout', help='抠取视频人物')
    cutout_parser.add_argument('input', help='输入视频路径')
    cutout_parser.add_argument('--model', default='u2net',
                              choices=['u2net', 'u2netp', 'u2net_human_seg', 'silueta', 'isnet-general-use', 'isnet-anime', 'birefnet-portrait'],
                              help='rembg模型名称（默认: u2net）')
    cutout_parser.add_argument('--format', default='webm',
                              choices=['webm', 'mov', 'png_sequence'],
                              help='输出格式（默认: webm）')
    cutout_parser.add_argument('--output', help='输出路径（默认: create/原文件名_cutout.格式）')

    info_parser = subparsers.add_parser('info', help='查看视频信息')
    info_parser.add_argument('input', help='输入视频路径')

    args = parser.parse_args()

    if not check_dependencies():
        return

    if args.command == 'preview':
        if not os.path.exists(args.input):
            print(f"✗ 文件不存在: {args.input}")
            return
        preview_frame(args.input, args.output, args.time, args.model)

    elif args.command == 'cutout':
        if not os.path.exists(args.input):
            print(f"✗ 文件不存在: {args.input}")
            return

        input_path = Path(args.input)
        create_dir = input_path.parent
        create_dir.mkdir(parents=True, exist_ok=True)

        ext_map = {'webm': '.webm', 'mov': '.mov', 'png_sequence': ''}
        ext = ext_map.get(args.format, '.webm')

        if args.output is None:
            args.output = str(create_dir / f"{input_path.stem}_cutout{ext}")
        else:
            output_path = Path(args.output)
            if not output_path.is_absolute():
                args.output = str(create_dir / args.output)

        print("=" * 50)
        print("视频人物抠图工具")
        print("=" * 50)
        print(f"输入视频: {args.input}")
        print(f"输出路径: {args.output}")
        print(f"输出格式: {args.format}")
        print(f"使用模型: {args.model}")
        print("=" * 50)
        print()

        cutout_video_ffmpeg(args.input, args.output, args.model, args.format)

    elif args.command == 'info':
        if not os.path.exists(args.input):
            print(f"✗ 文件不存在: {args.input}")
            return

        info = get_video_info(args.input)
        if info:
            print(f"视频信息: {args.input}")
            print(f"  分辨率: {info['width']}x{info['height']}")
            print(f"  帧率: {info['fps']} FPS")
            print(f"  总帧数: {info['total_frames']}")
            print(f"  时长: {info['duration']:.2f} 秒")
        else:
            print("✗ 无法读取视频信息")

    else:
        parser.print_help()


if __name__ == '__main__':
    main()
