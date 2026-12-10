from pathlib import Path

from PIL import Image, ImageDraw

from bot.services import ranklist


def test_ranklist_draw_text_handles_emoji(tmp_path: Path) -> None:
    image = Image.new("RGB", (360, 90), (255, 255, 255))
    draw = ImageDraw.Draw(image)
    font = ranklist._load_font(24, bold=True)

    ranklist._draw_text(draw, (12, 24), "蓝毛😡真可爱✨", font, (15, 23, 42))

    output = tmp_path / "emoji.png"
    image.save(output)
    assert output.stat().st_size > 0


def test_rank_row_only_displays_solved_counts(monkeypatch):
    from unittest.mock import Mock

    image = Image.new("RGB", (ranklist.WIDTH, 300), "white")
    draw = ImageDraw.Draw(image)
    text = Mock(wraps=draw.text)
    monkeypatch.setattr(draw, "text", text)
    font = ranklist._load_font(18)
    ranklist._draw_rank_row(
        image=image, draw=draw, y=0, rank=1,
        entry={"user_id": "123", "total_solved": 3,
               "difficulty_solved_counts": {"easy": 3}},
        user_name="Alice", avatar=None, fonts=(font, font, font, font, font),
    )
    displayed = " ".join(str(call.args[1]) for call in text.call_args_list)
    assert "Solved 3" in displayed
    assert "CF " not in displayed and "AT " not in displayed and "rating" not in displayed.lower()
    assert "rating" not in ranklist._ranklist_footer().lower()
