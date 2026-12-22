"""Conservative, deterministic instruction normalization.

This is a useful no-API baseline, not a substitute for semantic AI. It only
extracts preferences that are explicitly signaled by the user's wording.
"""
import re

from ai.models import EditingIntent, Pace


class InstructionInterpreter:
    MAX_INSTRUCTION_LENGTH = 4000

    def interpret(self, instruction: str) -> EditingIntent:
        if not isinstance(instruction, str):
            raise TypeError("Editing instruction must be text")
        clean = " ".join(instruction.split())
        if not clean:
            raise ValueError("Tell me what kind of edit you want.")
        if len(clean) > self.MAX_INSTRUCTION_LENGTH:
            raise ValueError("Editing instructions must be 4000 characters or fewer.")

        text = clean.casefold()
        pace = Pace.NORMAL
        if any(term in text for term in ("fast-paced", "fast paced", "quick cuts", "high energy", "energetic")):
            pace = Pace.FAST
        elif any(term in text for term in ("slow-paced", "slow paced", "calm", "cinematic slow")):
            pace = Pace.SLOW

        style = None
        style_terms = (
            "cinematic", "vlog", "travel", "documentary", "commercial",
            "social media", "music video", "highlight", "minimal",
        )
        for term in style_terms:
            if term in text:
                style = term
                break

        duration = None
        match = re.search(r"(?<![\w.])([+-]?\d{1,4}(?:\.\d+)?)[\s-]*(minutes?|mins?|seconds?|secs?|s)(?![a-z])", text)
        if match:
            duration = float(match.group(1))
            if match.group(2).startswith(("min",)):
                duration *= 60
            if not 0 < duration <= 3600:
                raise ValueError("Target duration must be greater than 0 and no more than 3600 seconds.")

        include_music = True if any(x in text for x in ("add music", "with music", "background music")) else None
        if any(x in text for x in ("no music", "without music", "mute the music")):
            include_music = False

        include_captions = True if any(
            x in text for x in ("add captions", "with captions", "captions", "subtitles")
        ) else None
        if any(x in text for x in ("no captions", "without captions", "no subtitles", "without subtitles")):
            include_captions = False

        transition = "dissolve" if any(x in text for x in ("dissolve", "crossfade")) else None
        aspect_ratio = None
        for ratio in ("9:16", "16:9", "1:1", "4:5"):
            if ratio in text:
                aspect_ratio = ratio
                break

        constraints = []
        if any(x in text for x in ("keep original audio", "keep the original sound")):
            constraints.append("preserve source audio")
        if any(x in text for x in ("don't crop", "do not crop", "no cropping")):
            constraints.append("do not crop source framing")

        questions = []
        if "music" in text and include_music is None:
            questions.append("Should background music be added, or should original audio remain?")
        if any(x in text for x in ("caption", "subtitle")) and include_captions is True:
            questions.append("Please provide caption text or a transcript; speech transcription is not enabled yet.")

        return EditingIntent(
            original_instruction=clean,
            style=style,
            pace=pace,
            target_duration_seconds=duration,
            include_music=include_music,
            include_captions=include_captions,
            transition=transition,
            aspect_ratio=aspect_ratio,
            constraints=constraints,
            unresolved_questions=questions,
        )
