# pip install opencv-python numpy
import argparse
import os
import subprocess
import cv2
import numpy as np
from pathlib import Path
from typing import Tuple, Optional


def remove_watermark_ffmpeg(
    input_path: str,
    output_path: str,
    x: int,
    y: int,
    width: int,
    height: int
) -> bool:
    """
    使用FFmpeg的delogo滤镜去除水印
    
    Args:
        input_path: 输入视频路径
        output_path: 输出视频路径
        x, y: 水印区域左上角坐标
        width, height: 水印区域宽高
    
    Returns:
        是否成功
    """
    cmd = [
        'ffmpeg',
        '-i', input_path,
        '-vf', f'delogo=x={x}:y={y}:w={width}:h={height}',
        '-c:a', 'copy',
        '-y',
        output_path
    ]
    
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True, encoding='utf-8', errors='ignore')
        print(f"✓ FFmpeg去水印完成: {output_path}")
        return True
    except subprocess.CalledProcessError as e:
        print(f"✗ FFmpeg处理失败: {e.stderr}")
        return False
    except FileNotFoundError:
        print("✗ 未找到FFmpeg，请确保已安装并添加到PATH")
        return False


def remove_watermark_opencv(
    input_path: str,
    output_path: str,
    x: int,
    y: int,
    width: int,
    height: int,
    method: str = 'inpaint_ns'
) -> bool:
    """
    使用OpenCV的图像修复算法去除水印

    Args:
        input_path: 输入视频路径
        output_path: 输出视频路径
        x, y: 水印区域左上角坐标
        width, height: 水印区域宽高
        method: 修复方法，'inpaint_ns'或'inpaint_telea'

    Returns:
        是否成功
    """
    cap = cv2.VideoCapture(input_path)

    if not cap.isOpened():
        print(f"✗ 无法打开视频: {input_path}")
        return False

    fps = int(cap.get(cv2.CAP_PROP_FPS))
    frame_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    frame_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    out = cv2.VideoWriter(output_path, fourcc, fps, (frame_width, frame_height))

    mask = np.zeros((frame_height, frame_width), dtype=np.uint8)
    mask[y:y+height, x:x+width] = 255

    inpaint_method = cv2.INPAINT_NS if method == 'inpaint_ns' else cv2.INPAINT_TELEA

    print(f"开始处理视频，共 {total_frames} 帧...")
    frame_count = 0

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        frame_count += 1
        if frame_count % 10 == 0:
            print(f"进度: {frame_count}/{total_frames} ({frame_count*100//total_frames}%)")

        repaired = cv2.inpaint(frame, mask, inpaintRadius=3, flags=inpaint_method)
        out.write(repaired)

    cap.release()
    out.release()

    print(f"✓ OpenCV去水印完成: {output_path}")
    return True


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
        'duration': int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) / cap.get(cv2.CAP_PROP_FPS)
    }
    cap.release()
    return info


def preview_frame(video_path: str, output_path: str, timestamp: float = 0):
    """
    提取视频帧用于预览和确定水印位置

    Args:
        video_path: 输入视频路径
        output_path: 输出图片路径
        timestamp: 时间戳（秒）
    """
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        print(f"✗ 无法打开视频: {video_path}")
        return

    fps = cap.get(cv2.CAP_PROP_FPS)
    frame_number = int(timestamp * fps)
    cap.set(cv2.CAP_PROP_POS_FRAMES, frame_number)

    ret, frame = cap.read()
    if ret:
        cv2.imwrite(output_path, frame)
        print(f"✓ 已提取 {timestamp}秒 处的帧到: {output_path}")
        print(f"  图片尺寸: {frame.shape[1]}x{frame.shape[0]}")
        print("  请使用图片查看工具打开，确定水印区域的坐标和大小")
    else:
        print(f"✗ 无法读取帧")

    cap.release()


def main():
    parser = argparse.ArgumentParser(
        description='视频去水印工具',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用示例:
  1. 提取帧预览（确定水印位置）:
     python clean_water_video.py preview input.mp4 --time 5
  
  2. 使用FFmpeg去水印:
     python clean_water_video.py remove input.mp4 --method ffmpeg --x 10 --y 10 --width 200 --height 50
  
  3. 使用OpenCV去水印:
     python clean_water_video.py remove input.mp4 --method opencv --x 10 --y 10 --width 200 --height 50 --output cleaned.mp4
  
  4. 查看视频信息:
     python clean_water_video.py info input.mp4
        """
    )

    subparsers = parser.add_subparsers(dest='command', help='子命令')

    # preview命令
    preview_parser = subparsers.add_parser('preview', help='提取视频帧预览')
    preview_parser.add_argument('input', help='输入视频路径')
    preview_parser.add_argument('--time', type=float, default=0, help='提取的时间点（秒）')
    preview_parser.add_argument('--output', default='preview_frame.png', help='输出图片路径')

    # remove命令
    remove_parser = subparsers.add_parser('remove', help='去除水印')
    remove_parser.add_argument('input', help='输入视频路径')
    remove_parser.add_argument('--method', choices=['ffmpeg', 'opencv'], default='ffmpeg',
                              help='去水印方法（默认: ffmpeg）')
    remove_parser.add_argument('--x', type=int, required=True, help='水印区域左上角X坐标')
    remove_parser.add_argument('--y', type=int, required=True, help='水印区域左上角Y坐标')
    remove_parser.add_argument('--width', type=int, required=True, help='水印区域宽度')
    remove_parser.add_argument('--height', type=int, required=True, help='水印区域高度')
    remove_parser.add_argument('--output', help='输出视频路径（默认: input_cleaned.mp4）')
    remove_parser.add_argument('--opencv-method', choices=['inpaint_ns', 'inpaint_telea'],
                              default='inpaint_ns', help='OpenCV修复方法（默认: inpaint_ns）')

    # info命令
    info_parser = subparsers.add_parser('info', help='查看视频信息')
    info_parser.add_argument('input', help='输入视频路径')

    args = parser.parse_args()

    if args.command == 'preview':
        if not os.path.exists(args.input):
            print(f"✗ 文件不存在: {args.input}")
            return
        preview_frame(args.input, args.output, args.time)

    elif args.command == 'remove':
        if not os.path.exists(args.input):
            print(f"✗ 文件不存在: {args.input}")
            return

        input_path = Path(args.input)
        create_dir = input_path.parent / "create"
        create_dir.mkdir(parents=True, exist_ok=True)
        
        if args.output is None:
            args.output = str(create_dir / f"{input_path.stem}_cleaned{input_path.suffix}")
        else:
            output_path = Path(args.output)
            if not output_path.is_absolute():
                args.output = str(create_dir / args.output)

        print(f"输入视频: {args.input}")
        print(f"输出视频: {args.output}")
        print(f"水印区域: x={args.x}, y={args.y}, width={args.width}, height={args.height}")
        print(f"使用方法: {args.method}")
        print()

        if args.method == 'ffmpeg':
            remove_watermark_ffmpeg(
                args.input, args.output,
                args.x, args.y, args.width, args.height
            )
        else:
            remove_watermark_opencv(
                args.input, args.output,
                args.x, args.y, args.width, args.height,
                args.opencv_method
            )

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
            print(f"✗ 无法读取视频信息")

    else:
        parser.print_help()


if __name__ == '__main__':
    main()
