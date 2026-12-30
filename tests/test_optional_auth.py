from pathlib import Path

from streamlit.testing.v1 import AppTest


APP_PATH = Path(__file__).resolve().parents[1] / "frontend" / "app.py"


def test_public_app_landing_page_does_not_require_authentication():
    app = AppTest.from_file(APP_PATH, default_timeout=20)
    app.run()

    assert not app.exception
    assert any(button.label == "Login" for button in app.button)
    assert any(button.label == "Register" for button in app.button)


def test_public_navigation_does_not_require_authentication():
    app = AppTest.from_file(APP_PATH, default_timeout=20)
    app.run()

    assert not app.exception
    navigation = app.radio[0]
    assert "Dashboard" in navigation.options
    assert "Image" in navigation.options
    assert "Audio" in navigation.options
    assert "Video" in navigation.options
    assert "History" not in navigation.options
    assert "My Stored Files" not in navigation.options


def test_public_image_page_is_accessible():
    app = AppTest.from_file(APP_PATH, default_timeout=20)
    app.run()
    navigation = next(radio for radio in app.radio if "Dashboard" in radio.options)
    navigation.set_value("Image")
    app.run()

    assert not app.exception
    navigation = next(radio for radio in app.radio if "Dashboard" in radio.options)
    assert navigation.value == "Image"
