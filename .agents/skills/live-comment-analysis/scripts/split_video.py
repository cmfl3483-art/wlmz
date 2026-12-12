"""Split the video track into ten-minute files by original presentation time."""
import argparse
import json
from pathlib import Path
from fractions import Fraction
import av


def split(source, folder):
    folder.mkdir(parents=True, exist_ok=False)
    parts = []
    output = None
    prev = None
    def close_part():
        for packet in out.encode(None):
            output.mux(packet)
        output.close()
        with av.open(str(folder / part['file'])) as check:
            if check.streams.video[0].frames != part['frames']:
                raise RuntimeError('分段帧数核对失败')
    try:
        with av.open(str(source)) as video:
            stream = video.streams.video[0]
            base = stream.time_base
            for i, frame in enumerate(video.decode(stream)):
                if frame.pts is None or frame.time_base != base:
                    raise ValueError('原片时间戳缺失或时间基准改变')
                if i == 0:
                    origin = frame.pts
                ticks = frame.pts - origin
                if prev is not None and ticks <= prev:
                    raise ValueError('时间戳倒序或重复')
                prev = ticks
                index = int(ticks * base // 600)
                if not parts or index != part['index']:
                    if output:
                        close_part()
                        output = None
                    if index != len(parts):
                        raise ValueError('检测到整段时间缺口，需核查')
                    part = dict(index=index, file=f'part-{index+1:03d}.mp4',
                                first_frame=i, first_tick=ticks, offset_ms=round(ticks*base*1000),
                                frames=0)
                    parts.append(part)
                    output = av.open(str(folder / part['file']), 'w')
                    out = output.add_stream('libx264', rate=stream.average_rate or Fraction(30))
                    out.width, out.height = frame.width, frame.height
                    out.pix_fmt = 'yuv420p' if frame.format.name == 'yuv420p' else 'yuv444p'
                    out.time_base = out.codec_context.time_base = base
                    out.options = {'preset':'veryfast', 'qp':'0', 'bf':'0'}
                frame.pts = ticks - part['first_tick']
                frame.pict_type = 0
                for packet in out.encode(frame):
                    output.mux(packet)
                part['frames'] += 1
                part['last_tick'] = ticks
            if not parts:
                raise ValueError('没有可解码画面')
            close_part()
            output = None
            total = sum(p['frames'] for p in parts)
            if stream.frames and total != stream.frames:
                raise ValueError('原片声明帧数和解码帧数不同')
            result = dict(time_base=str(base), origin_pts=origin, frames=total, parts=parts)
            (folder / 'manifest.json').write_text(json.dumps(result,indent=2), encoding='utf-8')
            return result
    finally:
        if output is not None:
            output.close()


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('source', type=Path)
    cli.add_argument('folder', type=Path)
    args = cli.parse_args()
    result = split(args.source, args.folder)
    print(len(result['parts']), 'parts,', result['frames'], 'frames')
