"""Frame coverage, adaptive OCR and continuous cross-part row tracking."""
import json
from collections import Counter
from fractions import Fraction
from pathlib import Path
import av
import cv2
import numpy as np
from rapidocr import RapidOCR
import tracking as tr


def scan(image, engine):
    result = engine(image[40:579], use_cls=False)
    lines = []
    if result.boxes is not None:
        for text, confidence, box in zip(result.txts, result.scores, result.boxes):
            x, y = box.min(axis=0)
            right, bottom = box.max(axis=0)
            lines.append(dict(x=int(x), y=int(y)+40, w=int(right-x), h=int(bottom-y),
                              text=text, confidence=float(confidence)))
    return dict(lines=[r for r in lines if r['y'] >= 206],
                gift=[r for r in lines if r['y'] < 218 and r['x'] < 475])


def extract(folder, manifest):
    cv2.setNumThreads(1)
    engine = RapidOCR(params={'EngineConfig.onnxruntime.intra_op_num_threads':2,
                               'EngineConfig.onnxruntime.inter_op_num_threads':1,
                               'Det.limit_type':'max','Det.limit_side_len':640})
    moving, gifts = tr.Tracker(True), tr.Tracker(False)
    lookup, coverage = {}, []
    for part in manifest['parts']:
        seg = part['index'] + 1
        dest = folder.parent / 'proof' / f'{seg:03}'
        dest.mkdir(parents=True, exist_ok=True)
        last, prev, seen, samples = -1000, None, 0, 0
        with av.open(str(folder / part['file'])) as video:
            for n, frame in enumerate(video.decode(video=0)):
                seen += 1
                if abs(frame.width/frame.height - 720/1588) > .055:
                    raise ValueError('画幅不同，请先校准评论区')
                ms = round(1000*(part['first_tick']*Fraction(manifest['time_base'])+frame.time))
                # Only the tracker uses virtual 30 Hz ticks. Proof uses actual PTS.
                tick = round(ms*.03)
                pixels = frame.to_ndarray(format='bgr24')
                if pixels.shape[:2] != (1588,720):
                    pixels = cv2.resize(pixels,(720,1588))
                image = pixels[910:1492,21:698]
                patch = image[210::4, :580:4]
                sig = (patch[:,:,0].astype('int16') - patch[:,:,2] > 45).sum(1)
                change = prev is None or np.abs(sig-prev).sum() >= 180
                prev = sig
                if n+1 < part['frames'] and tick-last < 12 and (tick-last < 5 or not change):
                    continue
                last = tick
                if tick in lookup:
                    tick += 1
                samples += 1
                stem = dest / str(part['first_frame']+n)
                cache = stem.with_suffix('.json')
                jpg = stem.with_suffix('.jpg')
                if cache.exists() and jpg.exists():
                    data = json.loads(cache.read_text())
                else:
                    data = scan(image,engine)
                    if not cv2.imwrite(str(jpg),image,[cv2.IMWRITE_JPEG_QUALITY,95]):
                        raise IOError('不能保存证据')
                    tmp = cache.with_suffix('.tmp')
                    tmp.write_text(json.dumps(data,ensure_ascii=False))
                    tmp.replace(cache)
                rows = tr.comments_at(data)
                for i,r in enumerate(rows):
                    r['neighbors'] = [rows[j]['raw'] if 0<=j<len(rows) else '' for j in (i-1,i+1)]
                moving.step(tick,rows)
                gifts.step(tick,tr.gifts_at(data))
                lookup[tick] = (ms,seg,str(jpg.relative_to(folder.parent)))
        if seen != part['frames']:
            raise ValueError('分段解码帧数不符')
        coverage.append(dict(segment=seg,decoded=seen,ocr=samples))
        print('segment',seg,'decoded',seen,'ocr',samples,flush=True)

    def event(track):
        e = tr.consolidate(track)
        e['ms'],e['segment'],_ = lookup[e['first']]
        e['evidence'] = lookup[e['proof']][2]
        e['neighbors'] = next(r.get('neighbors',[]) for r in track if r['frame']==e['proof'])
        e['last_ms'] = lookup[e['last']][0]
        return e
    events = tr.fuse_gifts([event(t) for t in moving.all], [event(t) for t in gifts.all])
    events.sort(key=lambda e:(e['ms'], e['proof_y']))
    counts = Counter()
    for e in events:
        prefix = 'C' if e['kind'] in ('评论','合并评论') else 'U' if e['kind']=='未决文字' else 'S'
        code = f"L{e['segment']:02}-{prefix}"
        counts[code] += 1
        e['id'] = code+f'{counts[code]:05}'
    return dict(events=events, coverage=coverage)
