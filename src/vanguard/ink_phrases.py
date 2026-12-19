"""Preserve observed spacing and rhythm across adjacent handwritten words."""
import statistics


def phrase_samples(image, row, folder, serial):
    """Crop short, adjacent phrases from one annotated writing line."""
    from PIL import Image

    words, unit = row["words"], row["unit"]
    result = []
    for count in (2, 3):
        for i in range(len(words)-count+1):
            group = words[i:i+count]
            if not all(word[0].isalpha() for word in group):
                continue
            if not all(0 <= b[1]-a[3] <= unit*2.2 and abs(b[5]-a[5]) <= unit*.8
                       for a, b in zip(group, group[1:])):
                continue
            text = " ".join(word[0] for word in group)
            if len(text) > 48:
                continue
            left, top = group[0][1], min(word[2] for word in group)
            right, bottom = group[-1][3], max(word[4] for word in group)
            baseline = statistics.median(word[5] for word in group)
            # Limit each word to its annotation to exclude ink from neighboring lines.
            crop = Image.new("L", (right-left, bottom-top), 255)
            for _, x, y, r, b, _ in group:
                crop.paste(image.crop((x, y, r, b)), (x-left, y-top))
            crop = crop.resize((crop.width*2, crop.height*2), Image.Resampling.BICUBIC)
            threshold = row.get("threshold", 160)
            crop = crop.point(lambda c: 0 if c < threshold else 255)
            bounds = crop.point(lambda c: 255-c).getbbox()
            if not bounds:
                continue
            _, ink_top, _, ink_bottom = bounds
            word_heights = []
            for _, x, y, r, b, _ in group:
                word = image.crop((x, y, r, b)).point(lambda c: 255 if c < threshold else 0)
                box = word.getbbox()
                if box:
                    word_heights.append(box[3]-box[1])
            if not word_heights:
                continue
            # Match the scale used for the constituent word samples.
            scale = min(31/unit, 70/statistics.median(word_heights))
            height = scale*(ink_bottom-ink_top)/2
            descent = max(0, scale*(ink_bottom/2+top-baseline))
            if not 10 <= height <= 140 or descent > min(height, 60):
                continue
            name = f"phrase-{serial+len(result)}.png"
            crop.save(folder/name)
            result.append(dict(text=text, image=name, height=height, descent=descent, phrase=True))
    return result


def choose_phrases(candidates, limit):
    """Keep up to two observations per phrase within the bank limit."""
    from collections import Counter

    frequency = Counter(item["text"] for item in candidates)
    candidates.sort(key=lambda item: (-frequency[item["text"]], -len(item["text"].split()),
                                      len(item["text"])))
    counts, result = Counter(), []
    for item in candidates:
        if counts[item["text"]] >= 2:
            continue
        result.append(item)
        counts[item["text"]] += 1
        if len(result) >= limit:
            break
    return result if limit > 0 else []
