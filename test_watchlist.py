import pytest
import tkinter as tk
from types import SimpleNamespace
import boxdlist
from boxdlist import (filter_movies, is_incomplete, load_movies, normalize,
                      pick_random, read_last_path, save_last_path,
                      sort_movies, year_as_int, year_range_error, valid_window_size, valid_sort_column,
                      valid_reverse_order, save_movies, is_newer, find_installer_url, fetch_latest_release, download_file, remove_movies,
                      count_new_movies, count_movies_by_decade, fit_on_screen, filter_recent, insert_movie, filter_complete,
                      initial_sort, count_duplicates, format_runtime, details_line, read_ratings, backup_csv, file_hash)
import build
from datetime import date, timedelta
import urllib.error
import io
import gzip
import json
from pathlib import Path
import http.client
import hashlib

def movie(name, year="2000", date="2024-01-01", url="https://boxd.it/x"):
    # Small helper to build a movie dict with sensible defaults
    return {"name": name, "year": year, "date": date, "url": url}

@pytest.fixture
def movies():
    return [
        movie("Amélie", "2001", "2024-03-01"),
        movie("Blade Runner", "1982", "2024-01-15"),
        movie("Cidade de Deus", "2002", "2024-02-10"),
        movie("No Year", "", "2024-04-01"),
    ]

def write_csv(path, lines, header="Date,Name,Year,Letterboxd URI"):
    # Writes a small CSV file and returns its path as a string
    path.write_text(header + "\n" + "\n".join(lines) + "\n",
                    encoding="utf-8")
    return str(path)

def names(items):
    return [m["name"] for m in items]

def table_names(app):
    # Each row has an id; the first value of a row is the movie name
    return [app.table.item(row, "values")[0]
            for row in app.table.get_children()]
    
def press(app, sequence):
    # Key events only reach a visible window that has focus
    app.deiconify()
    app.update()
    app.focus_force()
    app.update()
    app.event_generate(sequence)
    app.update()

# ---------- normalize ----------
def test_normalize_removes_accents_and_case():
    assert normalize("Amélie") == "amelie"
    assert normalize("AÇÃO") == "acao"

def test_normalize_empty_text():
    assert normalize("") == ""

# ---------- year_as_int ----------
@pytest.mark.parametrize("value, expected", [
    ("1999", 1999), (" 2001 ", 2001), ("", None), ("abc", None), ("19a9", None),
])
def test_year_as_int(value, expected):
    assert year_as_int(value) == expected


# ---------- year_range_error ----------
@pytest.mark.parametrize("low, high", [
    ("", ""),             # no limits at all
    ("1990", ""),         # only a minimum
    ("", "2000"),         # only a maximum
    ("1990", "2000"),     # normal range
    ("2000", "2000"),     # same year is valid
    (" 1990 ", " 2000 "), # outer spaces are ignored
])
def test_year_range_error_valid(low, high):
    assert year_range_error(low, high) is None


@pytest.mark.parametrize("low, high", [
    ("abc", ""),          # not a number
    ("199", ""),          # too short
    ("", "20000"),        # too long
    ("1990", "20a0"),     # mixed letters and digits
])
def test_year_range_error_needs_four_digits(low, high):
    assert year_range_error(low, high) == "Years must have 4 digits"

def test_year_range_error_inverted_range():
    assert year_range_error("2000", "1990") == "'From' is after 'to'"

# ---------- load_movies ----------
def test_load_movies_reads_columns(tmp_path):
    path = write_csv(tmp_path / "w.csv", [
        "2024-01-01,Amélie,2001,https://boxd.it/a",
        "2024-01-02,Blade Runner,1982,https://boxd.it/b",
    ])
    result, ignored = load_movies(path)
    assert ignored == 0
    assert result == [
        {"name": "Amélie", "year": "2001", "date": "2024-01-01",
         "url": "https://boxd.it/a"},
        {"name": "Blade Runner", "year": "1982", "date": "2024-01-02",
         "url": "https://boxd.it/b"},
    ]

def test_load_movies_accepts_bom(tmp_path):
    path = tmp_path / "w.csv"
    path.write_text(
        "Date,Name,Year,Letterboxd URI\n2024-01-01,X,2000,u\n",
        encoding="utf-8-sig")
    assert load_movies(str(path))[0][0]["name"] == "X"

def test_load_movies_short_row_does_not_crash(tmp_path):
    path = write_csv(tmp_path / "w.csv", ["2024-01-01,Only Name"])
    result, ignored = load_movies(path)
    assert ignored == 0
    assert result[0]["name"] == "Only Name"
    assert result[0]["year"] == ""
    assert result[0]["url"] == ""

def test_load_movies_missing_columns(tmp_path):
    path = write_csv(tmp_path / "w.csv", ["a,b"], header="Foo,Bar")
    with pytest.raises(ValueError):
        load_movies(path)

def test_load_movies_empty_file(tmp_path):
    path = tmp_path / "empty.csv"
    path.write_text("", encoding="utf-8")
    with pytest.raises(ValueError):
        load_movies(str(path))

def test_load_movies_missing_file(tmp_path):
    with pytest.raises(OSError):
        load_movies(str(tmp_path / "does_not_exist.csv"))

def test_load_movies_ignores_row_without_name(tmp_path):
    path = write_csv(tmp_path / "w.csv", [
        "2024-01-01,,2001,https://boxd.it/a",
        "2024-01-02,Blade Runner,1982,https://boxd.it/b",
    ])
    result, ignored = load_movies(path)
    assert names(result) == ["Blade Runner"]
    assert ignored == 1


def test_load_movies_blank_row_is_not_an_error(tmp_path):
    path = write_csv(tmp_path / "w.csv",
                     [",,,", "2024-01-02,X,1982,https://boxd.it/b"])
    result, ignored = load_movies(path)
    assert len(result) == 1
    assert ignored == 0


def test_load_movies_ignores_row_with_extra_columns(tmp_path):
    # The unquoted comma in the name creates an extra column
    path = write_csv(tmp_path / "w.csv", [
        "2024-01-01,Movie, with comma,2001,https://boxd.it/a",
        "2024-01-02,Good,1982,https://boxd.it/b",
    ])
    result, ignored = load_movies(path)
    assert names(result) == ["Good"]
    assert ignored == 1


def test_load_movies_invalid_fields_become_empty(tmp_path):
    path = write_csv(tmp_path / "w.csv", [
        "yesterday,Movie,abcd,weird-link",
    ])
    result, _ = load_movies(path)
    assert result == [{"name": "Movie", "year": "", "date": "", "url": ""}]

def test_is_incomplete():
    assert not is_incomplete(movie("A"))
    assert is_incomplete(movie("A", year=""))
    assert is_incomplete(movie("A", date=""))
    assert is_incomplete(movie("A", url=""))
    
@pytest.mark.parametrize("link, expected", [
    ("https://boxd.it/a", "https://boxd.it/a"),
    ("http://boxd.it/a", "http://boxd.it/a"),
    ("httpfoo", ""),          # starts with "http" but is not a link
    ("http", ""),
    ("ftp://x", ""),
])
def test_load_movies_link_needs_http_or_https(tmp_path, link, expected):
    path = write_csv(tmp_path / "w.csv", [f"2024-01-01,Movie,2001,{link}"])
    assert load_movies(path)[0][0]["url"] == expected

# ---------- filter_movies ----------
def test_filter_without_criteria_returns_everything(movies):
    assert filter_movies(movies, "", None, None) == movies


def test_filter_by_name_ignores_accents_and_case(movies):
    result = filter_movies(movies, "AMELIE", None, None)
    assert names(result) == ["Amélie"]

def test_filter_by_name_ignores_outer_spaces(movies):
    assert len(filter_movies(movies, "  blade  ", None, None)) == 1


def test_filter_by_year_range(movies):
    result = filter_movies(movies, "", 2000, 2002)
    assert names(result) == ["Amélie", "Cidade de Deus"]

def test_filter_min_year_only(movies):
    result = filter_movies(movies, "", 2002, None)
    assert names(result) == ["Cidade de Deus"]

def test_filter_max_year_only(movies):
    result = filter_movies(movies, "", None, 1990)
    assert names(result) == ["Blade Runner"]

def test_filter_with_range_excludes_movies_without_year(movies):
    result = filter_movies(movies, "", 1900, 2100)
    assert "No Year" not in names(result)

def test_filter_without_range_keeps_movies_without_year(movies):
    assert "No Year" in names(filter_movies(movies, "", None, None))

def test_filter_combines_name_and_year(movies):
    assert filter_movies(movies, "c", 2002, 2002) == [movies[2]]

def test_filter_no_results(movies):
    assert filter_movies(movies, "zzz", None, None) == []

# ---------- sort_movies ----------
def test_sort_without_column_returns_copy_in_same_order(movies):
    result = sort_movies(movies, None, False)
    assert result == movies
    assert result is not movies

def test_sort_does_not_change_original_list(movies):
    original = list(movies)
    sort_movies(movies, "year", True)
    assert movies == original

def test_sort_by_name(movies):
    assert names(sort_movies(movies, "name", False)) == [
        "Amélie", "Blade Runner", "Cidade de Deus", "No Year"]

def test_sort_by_name_reversed(movies):
    assert names(sort_movies(movies, "name", True))[0] == "No Year"

def test_sort_by_year_is_numeric_with_empty_first(movies):
    assert names(sort_movies(movies, "year", False)) == [
        "No Year", "Blade Runner", "Amélie", "Cidade de Deus"]

def test_sort_year_is_not_alphabetical():
    # As text "1000" < "999", but as numbers 999 < 1000
    items = [movie("A", "999"), movie("B", "1000")]
    assert names(sort_movies(items, "year", False)) == ["A", "B"]

def test_sort_by_date(movies):
    assert names(sort_movies(movies, "date", False)) == [
        "Blade Runner", "Cidade de Deus", "Amélie", "No Year"]

# ---------- pick_random ----------
def test_random_never_repeats_the_last_one(movies):
    last = movies[0]
    for _ in range(200):
        assert pick_random(movies, last) is not last

def test_random_with_a_single_movie_returns_it(movies):
    only = [movies[0]]
    assert pick_random(only, movies[0]) is movies[0]

def test_random_without_last(movies):
    assert pick_random(movies, None) in movies

def test_random_uses_random_choice(movies, monkeypatch):
    # Replace random.choice so the result is predictable
    monkeypatch.setattr(boxdlist.random, "choice", lambda seq: seq[-1])
    assert pick_random(movies, None) is movies[-1]

# ---------- config ----------
def test_config_save_and_read(tmp_path, monkeypatch):
    monkeypatch.setattr(boxdlist, "CONFIG_FILE", tmp_path / "cfg.json")
    save_last_path("/tmp/w.csv")
    assert read_last_path() == "/tmp/w.csv"

def test_config_missing_returns_none(tmp_path, monkeypatch):
    monkeypatch.setattr(boxdlist, "CONFIG_FILE", tmp_path / "missing.json")
    assert read_last_path() is None

def test_config_corrupted_returns_none(tmp_path, monkeypatch):
    cfg = tmp_path / "cfg.json"
    cfg.write_text("{this is not json", encoding="utf-8")
    monkeypatch.setattr(boxdlist, "CONFIG_FILE", cfg)
    assert read_last_path() is None

def test_config_save_in_missing_folder_does_not_crash(tmp_path, monkeypatch):
    monkeypatch.setattr(boxdlist, "CONFIG_FILE",
                        tmp_path / "missing_folder" / "cfg.json")
    save_last_path("/tmp/w.csv")  # should not raise an error
    assert (tmp_path / "missing_folder" / "cfg.json").exists()
    
def test_config_reads_old_key(tmp_path, monkeypatch):
    # Config files created before the rename still work
    cfg = tmp_path / "cfg.json"
    cfg.write_text('{"ultimo_csv": "/tmp/old.csv"}', encoding="utf-8")
    monkeypatch.setattr(boxdlist, "CONFIG_FILE", cfg)
    assert read_last_path() == "/tmp/old.csv"

def test_config_new_key_wins_over_old(tmp_path, monkeypatch):
    cfg = tmp_path / "cfg.json"
    cfg.write_text('{"last_csv": "/tmp/new.csv", "ultimo_csv": "/tmp/old.csv"}',
                   encoding="utf-8")
    monkeypatch.setattr(boxdlist, "CONFIG_FILE", cfg)
    assert read_last_path() == "/tmp/new.csv"
    
    # ---------- details cache on disk ----------
def cache_file(tmp_path, monkeypatch, name="cache.json"):
    # points the cache to a temp file, so the real one is never touched
    path = tmp_path / name
    monkeypatch.setattr(boxdlist, "DETAILS_CACHE_FILE", path)
    return path

@pytest.mark.parametrize("key, text", [
    (("Amélie", "2001"), "Amélie|2001"),
    (("No Year", ""), "No Year|"),           # movie without a year
    (("A|B", "2000"), "A|B|2000"),           # "|" inside the name
])
def test_key_text_round_trip(key, text):
    assert boxdlist.key_to_text(key) == text
    assert boxdlist.text_to_key(text) == key

def test_details_cache_save_and_read(tmp_path, monkeypatch):
    cache_file(tmp_path, monkeypatch)
    original = {("Amélie", "2001"): {"genres": ["Comedy"], "runtime": 122},
                ("No Year", ""): {"overview": "A story."}}
    boxdlist.write_details_cache(original)
    assert boxdlist.read_details_cache() == original

def test_details_cache_keeps_accents_readable(tmp_path, monkeypatch):
    path = cache_file(tmp_path, monkeypatch)
    boxdlist.write_details_cache({("Amélie", "2001"): {}})
    # ensure_ascii=False, so the file has "Amélie" and not "Am\u00e9lie"
    assert "Amélie" in path.read_text(encoding="utf-8")

def test_details_cache_missing_returns_empty(tmp_path, monkeypatch):
    cache_file(tmp_path, monkeypatch, "missing.json")
    assert boxdlist.read_details_cache() == {}

def test_details_cache_corrupted_returns_empty(tmp_path, monkeypatch):
    path = cache_file(tmp_path, monkeypatch)
    path.write_text("{this is not json", encoding="utf-8")
    assert boxdlist.read_details_cache() == {}

def test_details_cache_not_a_dict_returns_empty(tmp_path, monkeypatch):
    path = cache_file(tmp_path, monkeypatch)
    path.write_text('["not", "a", "dict"]', encoding="utf-8")
    assert boxdlist.read_details_cache() == {}

def test_details_cache_ignores_invalid_entries(tmp_path, monkeypatch):
    path = cache_file(tmp_path, monkeypatch)
    # first has no "|", second has details that are not a dict
    path.write_text('{"no separator": {}, "A|2000": "text"}', encoding="utf-8")
    assert boxdlist.read_details_cache() == {}

def test_details_cache_keeps_valid_entries_next_to_invalid_ones(tmp_path, monkeypatch):
    path = cache_file(tmp_path, monkeypatch)
    path.write_text('{"bad": {}, "A|2000": {"runtime": 90}}', encoding="utf-8")
    assert boxdlist.read_details_cache() == {("A", "2000"): {"runtime": 90}}

def test_details_cache_save_in_missing_folder_creates_it(tmp_path, monkeypatch):
    path = tmp_path / "missing_folder" / "cache.json"
    monkeypatch.setattr(boxdlist, "DETAILS_CACHE_FILE", path)
    boxdlist.write_details_cache({("A", "2000"): {}})   # should not raise an error
    assert path.exists()

def test_details_cache_save_error_does_not_crash(tmp_path, monkeypatch):
    # the "file" is really a folder, so writing to it fails with an OSError
    folder = tmp_path / "cache.json"
    folder.mkdir()
    monkeypatch.setattr(boxdlist, "DETAILS_CACHE_FILE", folder)
    boxdlist.write_details_cache({("A", "2000"): {}})   # must be silent
    
# UI testing

@pytest.fixture(scope="session")
def _window():
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(boxdlist, "read_last_path", lambda: None)
        mp.setattr(boxdlist, "read_config", lambda: {})
        mp.setattr(boxdlist, "read_details_cache", lambda: {})
        mp.setattr(boxdlist, "read_ratings_cache", lambda: ({}, None))
        try:
            window = boxdlist.App()
        except tk.TclError as error:
            pytest.skip(f"Could not create window: {error}")
    window.withdraw()
    yield window
    window.destroy()
    
class FakeExecutor:
    """Pretends to be ThreadPoolExecutor. It only records what it was asked."""
    def __init__(self):
        self.submitted = []        # (function, args) of every submit
        self.shutdown_calls = []   # arguments of every shutdown
    def submit(self, func, *args):
        self.submitted.append((func, args))
    def shutdown(self, **kwargs):
        self.shutdown_calls.append(kwargs)
    
@pytest.fixture
def app(_window, monkeypatch):
    # UI tests must never call the real proxy
    monkeypatch.setattr(boxdlist, "fetch_movie_details", lambda name, year: None)
    monkeypatch.setattr(boxdlist, "write_details_cache", lambda cache: None)
    monkeypatch.setattr(boxdlist, "download_ratings", lambda: None)
    monkeypatch.setattr(boxdlist, "read_downloaded_ratings", lambda path, wanted: None)
    monkeypatch.setattr(boxdlist, "write_ratings_cache", lambda ratings, today: None)
    monkeypatch.setattr(boxdlist, "write_config", lambda data: None)
    monkeypatch.setattr(_window, "executor", FakeExecutor())
    fake_threads(monkeypatch)
    _window.prefetch_total = 0
    _window.prefetch_done = 0
    # Back to a clean state before each test
    _window.withdraw()
    _window.genre_vars.clear()
    _window.last_pool = None
    _window.overview_full = ""
    for job in ("_refresh_job", "_cells_job", "_fit_job"):
        setattr(_window, job, None)
    _window.set_movies([])
    _window.sort_column = None
    _window.reverse_order = False
    _window.details_cache.clear()
    _window.details_target = None
    _window.details_inflight.clear()
    _window.details_failed.clear()
    _window.posters.clear()
    _window.posters_inflight.clear()
    _window.posters_failed.clear()
    _window.summary_movies = []
    _window.ratings = {}
    _window.ratings_updated = None
    _window.ratings_loading = False
    _window.ratings_downloading = False
    _window.ratings_file = None
    _window.status.config(text="")
    _window._status_job = None
    _window.stop_pulse()
    _window._cells_job = None
    _window.update_url = None
    _window.update_hash = None
    _window.downloading = False
    return _window
    
def test_warning_when_no_csv(app):
    # A fresh app has no movies, so it asks for an import
    assert app.warning.cget("text") == "Import a CSV to begin (Ctrl+O)"
    
def test_counter_shows_total(app, movies):
    app.set_movies(movies)
    # 4 movies in the fixture, all visible at the start
    assert app.counter.cget("text") == "4 / 4"
    
def test_counter_with_search(app, movies):
    app.set_movies(movies)
    app.search.set("blade") # searches to make only one movie appear
    app.update_list()
    assert app.counter.cget("text") == "1 / 4"
    
def test_warning_when_search_has_no_results(app, movies):
    app.set_movies(movies)
    app.search.set("zxjcijsioefho")
    app.update_list()
    assert app.warning.cget("text") == "No movies match the filters"
    
def test_warning_hidden_when_movies_are_visible(app, movies):
    app.set_movies(movies)
    assert app.warning.place_info() == {}
    
def test_table_shows_all_movies(app, movies):
    app.set_movies(movies)
    assert len(table_names(app)) == 4

def test_sort_table_by_name(app, movies):
    app.set_movies(list(reversed(movies)))
    app.sort("name")
    assert table_names(app) == ["Amélie", "Blade Runner", "Cidade de Deus", "No Year"]
    
def test_sort_table_by_double_clicking(app, movies):
    app.set_movies(movies)
    app.sort("name")
    app.sort("name")
    assert table_names(app) == ["No Year", "Cidade de Deus", "Blade Runner", "Amélie"]
    
def test_sort_other_column_resets_direction(app, movies):
    app.set_movies(movies)
    app.sort("name")
    app.sort("name")
    assert app.reverse_order is True
    app.sort("year")
    assert app.reverse_order is False
    assert table_names(app) == ["No Year", "Blade Runner", "Amélie", "Cidade de Deus"]
    
def test_decade_dropdown_lists_decades(app, movies):
    app.set_movies(movies)
    assert list(app.decade.cget("values")) == ["All", "1980s (1)", "2000s (2)"]
    
def test_decade_filters_table(app, movies):
    app.set_movies(movies)
    app.decade.set("2000s")
    app.select_decade()
    app.update_list()
    assert app.year_min.get() == "2000"
    assert app.year_max.get() == "2009"
    assert table_names(app) == ["Amélie", "Cidade de Deus"]
    
def test_random_movie_shows_result(app, movies):
    app.set_movies([movies[0]])
    app.random_movie()
    assert app.result.cget("text") == "Amélie (2001)"
    assert app.table.selection() == ("0",)
    
def test_random_with_no_movies_shows_message(app, monkeypatch):
    shown = []
    # Replace the real popup with a function that only records the call
    monkeypatch.setattr(boxdlist.messagebox, "showinfo",
                        lambda *args, **kwargs: shown.append(args))
    app.random_movie()  # the app is empty, so it should show the popup
    # The popup was called exactly once
    assert len(shown) == 1
    # args[0] is the window title, args[1] is the message
    assert shown[0][1] == "No movies to choose from. Import a CSV first."
    
def test_clear_filters(app, movies):
    app.set_movies(movies)
    app.search.set("blade")
    app.decade.set("2000s")
    app.select_decade()
    app.clear_filters()
    assert app.search.get() == ""
    assert app.year_min.get() == ""
    assert app.year_max.get() == ""
    assert app.decade.get() == "All"
    assert len(table_names(app)) == 4
    
def test_ctrl_r_shortcuts_pick_random_movie(app, monkeypatch):
    called = []
    # Replace the real method with one that only records the call
    monkeypatch.setattr(app, "random_movie", lambda: called.append(1))
    press(app, "<Control-r>")
    assert len(called) == 1
    press(app, "<Control-R>")
    assert len(called) == 2
    
def test_ctrl_f_shortcuts_focus_search(app):
    app.search.set("blade")
    press(app, "<Control-f>")
    assert app.focus_get() is app.search_entry
    assert app.search_entry.selection_present()
    press(app, "<Tab>")
    assert app.focus_get() is not app.search_entry
    press(app, "<Control-F>")
    assert app.focus_get() is app.search_entry
    assert app.search_entry.selection_present()
    
def test_copy_name_puts_movie_in_clipboard(app, movies):
    app.set_movies([movies[0]])
    app.table.selection_set("0")
    app.copy_name()
    assert app.clipboard_get() == "Amélie"
    
@pytest.mark.parametrize("value, expected", [
    ("900x650", "900x650"),    # good value is kept
    ("banana", boxdlist.DEFAULT_SIZE),     # bad text falls back
    (12345, boxdlist.DEFAULT_SIZE),        # not even text
    (None, boxdlist.DEFAULT_SIZE),         # key missing in the file
    ("900x650+120+80", "900x650+120+80"),     # size and position are kept
    ("900x650+-1920+0", "900x650+-1920+0"),   # negative position (second monitor)
    ("900x650+120", boxdlist.DEFAULT_SIZE), # half a position falls back
])
def test_valid_window_size(value, expected):
    assert valid_window_size(value) == expected
    
SCREEN = (0, 0, 1920, 1080)
@pytest.mark.parametrize("size, screen, expected", [
    ("900x650", SCREEN, "900x650"),                          # no position: unchanged
    ("900x650+120+80", SCREEN, "900x650+120+80"),            # inside: kept
    ("900x650+1500+60", SCREEN, "900x650+1500+60"),          # half outside: still kept
    ("900x650+1950+60", SCREEN, "900x650"),                  # monitor is gone: dropped
    ("900x650+-32000+-32000", SCREEN, "900x650"),            # minimized on Windows: dropped
    ("900x650+-1920+0", (-1920, 0, 1920, 1080), "900x650+-1920+0"),  # monitor on the left: kept
    ("900x650+1850+60", SCREEN, "900x650"),   # only 70 px visible: dropped
    ("900x650+120+1050", SCREEN, "900x650"),  # only 30 px visible at the bottom: dropped
    ("900x650+120+-30", SCREEN, "900x650"),   # title bar above the screen: dropped
])
def test_fit_on_screen(size, screen, expected):
    assert fit_on_screen(size, screen) == expected
    
@pytest.mark.parametrize("value, expected", [
    ("name", "name"),    # good value is kept
    ("banana", None),     # bad text falls back
    (12345, None),        # not even text
    (None, None),         # key missing in the file
    (["name"], None),     # a list instead of text
])
def test_valid_sort_column(value,expected):
    assert valid_sort_column(value) == expected
    
@pytest.mark.parametrize("value, expected", [
    (True, True),    # good value is kept
    (False, False),     # bad text falls back
    ("yes", False),        # not even text
    (None, False),         # key missing in the file
])
def test_valid_reverse_order(value,expected):
    assert valid_reverse_order(value) == expected
    
def test_on_close_saves_settings(app, monkeypatch):
    saved = {}
    # Fake config that already has a saved CSV
    monkeypatch.setattr(boxdlist, "read_config", lambda: {"last_csv": "/tmp/w.csv"})
    # Capture what would be written, instead of touching the real file
    monkeypatch.setattr(boxdlist, "write_config", lambda data: saved.update(data))
    # Do not really close the shared test window
    monkeypatch.setattr(app, "destroy", lambda: None)
    app.sort_column = "year"
    app.reverse_order = True
    # show the window so it has a real size
    app.deiconify()
    app.geometry("900x650")
    app.update()
    app.on_close()
    assert saved["sort_column"] == "year"
    assert saved["reverse_order"] is True
    assert saved["last_csv"] == "/tmp/w.csv"   # must still be there
    assert boxdlist.VALID_SIZE.fullmatch(saved["window_size"])
    
def test_on_close_saves_details_cache(app, monkeypatch):
    saved = []
    monkeypatch.setattr(boxdlist, "read_config", lambda: {})
    monkeypatch.setattr(boxdlist, "write_config", lambda data: None)
    # capture what would be written to the cache file
    monkeypatch.setattr(boxdlist, "write_details_cache",
                        lambda cache: saved.append(dict(cache)))
    monkeypatch.setattr(app, "destroy", lambda: None)
    app.details_cache[("Amélie", "2001")] = {"runtime": 122}
    app.on_close()
    assert saved == [{("Amélie", "2001"): {"runtime": 122}}]
    
def test_save_movies_round_trip(tmp_path, movies):
    path = str(tmp_path / "out.csv")
    save_movies(path, movies)
    result, ignored = load_movies(path)
    assert ignored == 0
    assert result == movies
    
def test_save_movies_keeps_commas_in_names(tmp_path):
    path = str(tmp_path / "out.csv")
    original = [movie("Movie, with comma")]
    save_movies(path, original)
    result, ignored = load_movies(path)
    assert result == original
    assert ignored == 0
    
def test_export_csv_saves_only_visible_movies(app, movies, tmp_path, monkeypatch):
    out = tmp_path / "out.csv"
    # Fake "Save as" window: returns a path instead of asking
    monkeypatch.setattr(boxdlist.filedialog, "asksaveasfilename",
                        lambda **kwargs: str(out))
    app.set_movies(movies)
    app.search.set("blade")
    app.update_list()
    app.export_csv()
    result, _ = load_movies(str(out))
    assert names(result) == ["Blade Runner"]

def test_export_csv_shows_a_status_message(app, movies, tmp_path, monkeypatch):
    out = tmp_path / "out.csv"
    monkeypatch.setattr(boxdlist.filedialog, "asksaveasfilename",
                        lambda **kwargs: str(out))
    app.set_movies(movies)
    app.status.config(text="")
    app.export_csv()
    assert app.status.cget("text") == "4 movies exported"

def test_export_csv_with_one_movie_uses_the_singular(app, movies, tmp_path, monkeypatch):
    out = tmp_path / "out.csv"
    monkeypatch.setattr(boxdlist.filedialog, "asksaveasfilename",
                        lambda **kwargs: str(out))
    app.set_movies(movies)
    app.search.set("blade")
    app.update_list()
    app.status.config(text="")
    app.export_csv()
    assert app.status.cget("text") == "1 movie exported"

def test_export_csv_error_shows_no_status_message(app, movies, tmp_path, monkeypatch):
    monkeypatch.setattr(boxdlist.filedialog, "asksaveasfilename",
                        lambda **kwargs: str(tmp_path / "out.csv"))
    def fail(path, items):
        raise OSError("disk full")
    monkeypatch.setattr(boxdlist, "save_movies", fail)
    monkeypatch.setattr(boxdlist.messagebox, "showerror", lambda *a, **k: None)
    app.set_movies(movies)
    app.status.config(text="")
    app.export_csv()
    assert app.status.cget("text") == ""
    
def test_export_csv_cancel_does_nothing(app, monkeypatch, movies):
    app.set_movies(movies)
    # Fake "Save as" window: returns "" to simulate user cancelling
    monkeypatch.setattr(boxdlist.filedialog, "asksaveasfilename",
                    lambda **kwargs: "")
    called = []
    # Fake save: only records that it was called
    monkeypatch.setattr(boxdlist, "save_movies",
                    lambda path, movies: called.append(path))
    app.export_csv()
    assert called == []  # save_movies was not called
    
def test_export_csv_with_no_movies_shows_message(app, monkeypatch):
    shown = []
    monkeypatch.setattr(boxdlist.messagebox, "showinfo",
                    lambda *args, **kwargs: shown.append(args))
    app.export_csv()
    assert len(shown) == 1
    assert shown[0][1] == "No movies to export."
    
def test_buttons_hidden_when_no_visible_movies(app, movies):
    # empty app: nothing to pick or export
    assert app.random_button.winfo_manager() == ""
    assert app.export_button.winfo_manager() == ""
    assert app.open_button.winfo_manager() == ""
    app.set_movies(movies)
    assert app.random_button.winfo_manager() == "pack"
    assert app.export_button.winfo_manager() == "pack"
    assert app.open_button.winfo_manager() == "pack"
    # a search with no results hides them again
    app.search.set("zzz")
    app.update_list()
    assert app.random_button.winfo_manager() == ""
    assert app.export_button.winfo_manager() == ""
    assert app.open_button.winfo_manager() == ""
    
@pytest.mark.parametrize("latest, current, expected", [
    ("v1.0.7", "1.0.6", True),
    ("v1.0.10", "1.0.9", True),
    ("v1.0.6", "1.0.6", False),
    ("v1.0.5", "1.0.6", False),
    ("abc", "1.0.6", False)
])
def test_is_newer(latest, current, expected):
    assert is_newer(latest, current) == expected

def test_find_installer_url_finds_the_exe():
    release = {"assets": [
        {"name": "other.zip", "browser_download_url": "https://x/other.zip"},
        {"name": "BoxdListSetup.exe", "browser_download_url": "https://x/setup.exe"},
    ]}
    assert find_installer_url(release) == "https://x/setup.exe"
    
def test_find_installer_url_returns_none_if_not_found():
    release = {"assets": [
        {"name": "other.zip", "browser_download_url": "https://x/other.zip"},
    ]}
    assert find_installer_url(release) is None
    
def test_find_installer_url_returns_none_if_no_assets():
    release = {"assets": []}
    assert find_installer_url(release) is None
    
# ---------- network (no real internet is used) ----------
class FakeResponse:
    """Pretends to be the object that urlopen returns."""
    def __init__(self, body: bytes):
        self.body = body

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def fake_urlopen(body: bytes):
    # Returns a replacement for urlopen that always answers with 'body'
    return lambda url, timeout=None: FakeResponse(body)

def test_fetch_latest_release_returns_the_data(monkeypatch):
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen",
                        fake_urlopen(b'{"tag_name": "v1.0.9"}'))
    assert fetch_latest_release() == {"tag_name": "v1.0.9"}

def test_fetch_latest_release_invalid_json_returns_none(monkeypatch):
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen",
                        fake_urlopen(b"this is not json"))
    assert fetch_latest_release() is None


def test_fetch_latest_release_ignores_json_that_is_not_a_dict(monkeypatch):
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen",
                        fake_urlopen(b'["not", "a", "dict"]'))
    assert fetch_latest_release() is None


def test_fetch_latest_release_network_error_returns_none(monkeypatch):
    def no_internet(url, timeout=None):
        raise OSError("no internet")
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen", no_internet)
    assert fetch_latest_release() is None

class CutStream(io.BytesIO):
    """Gives some bytes, then the connection drops."""
    def __init__(self):
        super().__init__(b"partial")
        self.reads = 0
    def read(self, size=-1):
        self.reads += 1
        if self.reads > 1:
            raise OSError("connection lost")
        return super().read(size)

def test_download_file_success_writes_the_bytes(monkeypatch, tmp_path):
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen",
                        lambda url, timeout=None: io.BytesIO(b"file-content"))
    target = tmp_path / "setup.exe"
    assert download_file("https://x/setup.exe", target) is True
    assert target.read_bytes() == b"file-content"

def test_download_file_uses_a_timeout(monkeypatch, tmp_path):
    seen = []
    def fake(url, timeout=None):
        seen.append(timeout)
        return io.BytesIO(b"x")
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen", fake)
    download_file("https://x/setup.exe", tmp_path / "setup.exe")
    assert seen == [boxdlist.DOWNLOAD_TIMEOUT]

def test_download_file_failure_returns_false(monkeypatch, tmp_path):
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen",
                        raises(OSError("connection lost")))
    assert download_file("https://x/setup.exe", tmp_path / "setup.exe") is False

def test_download_file_timeout_returns_false(monkeypatch, tmp_path):
    # a stalled connection raises TimeoutError, which is a kind of OSError
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen",
                        raises(TimeoutError("timed out")))
    assert download_file("https://x/setup.exe", tmp_path / "setup.exe") is False

def test_download_file_cut_connection_deletes_the_partial_file(monkeypatch, tmp_path):
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen",
                        lambda url, timeout=None: CutStream())
    target = tmp_path / "setup.exe"
    assert download_file("https://x/setup.exe", target) is False
    assert not target.exists()

def test_download_file_incomplete_read_returns_false(monkeypatch, tmp_path):
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen",
                        raises(http.client.IncompleteRead(b"abc")))
    assert download_file("https://x/setup.exe", tmp_path / "setup.exe") is False
    
def test_fetch_movie_details_returns_the_data(monkeypatch):
    body = b'{"genres": ["Comedy"], "runtime": 122, "overview": "A story."}'
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen", fake_urlopen(body))
    result = boxdlist.fetch_movie_details("Amelie", "2001")
    assert result == {"genres": ["Comedy"], "runtime": 122, "overview": "A story."}
    
def capture_urls(monkeypatch, body=b"{}"):
    # Fake urlopen that remembers every address it was asked for
    seen = []
    def fake(url, timeout=None):
        seen.append(url)
        return FakeResponse(body)
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen", fake)
    return seen

def test_fetch_movie_details_invalid_json_returns_none(monkeypatch):
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen",
                        fake_urlopen(b"this is not json"))
    assert boxdlist.fetch_movie_details("Amelie", "2001") is None


def test_fetch_movie_details_json_that_is_not_a_dict_returns_none(monkeypatch):
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen",
                        fake_urlopen(b'["not", "a", "dict"]'))
    assert boxdlist.fetch_movie_details("Amelie", "2001") is None

def test_fetch_movie_details_network_error_returns_none(monkeypatch):
    def no_internet(url, timeout=None):
        raise OSError("no internet")
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen", no_internet)
    assert boxdlist.fetch_movie_details("Amelie", "2001") is None


def test_fetch_movie_details_not_found_returns_none(monkeypatch):
    # the proxy answers 404 when TMDB does not know the movie;
    # urlopen raises HTTPError, which is a kind of OSError
    def not_found(url, timeout=None):
        raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen", not_found)
    assert boxdlist.fetch_movie_details("zzzxqwv", "") is None


def test_fetch_movie_details_asks_the_proxy_with_name_and_year(monkeypatch):
    seen = capture_urls(monkeypatch)
    boxdlist.fetch_movie_details("Amelie", "2001")
    assert len(seen) == 1
    assert seen[0].startswith(boxdlist.DETAILS_API + "?")
    assert "name=Amelie" in seen[0]
    assert "year=2001" in seen[0]


def test_fetch_movie_details_without_year_does_not_send_it(monkeypatch):
    seen = capture_urls(monkeypatch)
    boxdlist.fetch_movie_details("Amelie", "")
    assert "year=" not in seen[0]


def test_fetch_movie_details_encodes_accents(monkeypatch):
    seen = capture_urls(monkeypatch)
    boxdlist.fetch_movie_details("Amélie", "2001")
    assert "Am%C3%A9lie" in seen[0]
    assert "é" not in seen[0]


def test_fetch_movie_details_encodes_ampersand_in_name(monkeypatch):
    # a raw "&" would cut the name in half and "Jerry" would look like a new parameter
    seen = capture_urls(monkeypatch)
    boxdlist.fetch_movie_details("Tom & Jerry", "2021")
    assert "name=Tom+%26+Jerry" in seen[0]
    
def test_fetch_movie_details_waits_for_the_proxy_timeout(monkeypatch):
    seen = []
    def fake(url, timeout=None):
        seen.append(timeout)
        return FakeResponse(b"{}")
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen", fake)
    boxdlist.fetch_movie_details("Amelie", "2001")
    assert seen == [boxdlist.DETAILS_TIMEOUT]

# ---------- build script ----------
def test_set_app_version_changes_only_that_line(tmp_path):
    path = tmp_path / "app.py"
    path.write_text('X = 1\nAPP_VERSION = "1.0.0"\nY = 2\n', encoding="utf-8")
    build.set_app_version("1.0.1", str(path))
    assert path.read_text(encoding="utf-8") == 'X = 1\nAPP_VERSION = "1.0.1"\nY = 2\n'

def test_set_app_version_keeps_windows_line_endings(tmp_path):
    path = tmp_path / "app.py"
    path.write_bytes(b'APP_VERSION = "1.0.0"\r\nY = 2\r\n')
    build.set_app_version("1.0.1", str(path))
    assert path.read_bytes() == b'APP_VERSION = "1.0.1"\r\nY = 2\r\n'

def test_set_app_version_stops_if_line_is_missing(tmp_path):
    path = tmp_path / "app.py"
    path.write_text("Y = 2\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        build.set_app_version("1.0.1", str(path))
    assert path.read_text(encoding="utf-8") == "Y = 2\n"   # file untouched


def test_find_iscc_prefers_the_path(monkeypatch):
    monkeypatch.setattr(build.shutil, "which", lambda name: "C:/tools/ISCC.exe")
    assert build.find_iscc() == "C:/tools/ISCC.exe"

def test_find_iscc_uses_fallback_path(monkeypatch, tmp_path):
    fake = tmp_path / "ISCC.exe"
    fake.write_text("", encoding="utf-8")
    monkeypatch.setattr(build.shutil, "which", lambda name: None)
    monkeypatch.setattr(build, "ISCC_PATH", str(fake))
    assert build.find_iscc() == str(fake)

def test_find_iscc_returns_none_if_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(build.shutil, "which", lambda name: None)
    monkeypatch.setattr(build, "ISCC_PATH", str(tmp_path / "nope.exe"))
    assert build.find_iscc() is None
    
# ---------- remove_movies ----------
def test_remove_movie_removes_only_the_target(movies):
    result = remove_movies(movies, [movies[1]])
    assert names(result) == ["Amélie", "Cidade de Deus", "No Year"]

def test_remove_movie_with_duplicates_removes_only_one():
    # two movies with the same data, but they are different objects
    first, second = movie("Same"), movie("Same")
    result = remove_movies([first, second], [first])
    assert len(result) == 1
    assert result[0] is second


def test_remove_movie_does_not_change_original_list(movies):
    original = list(movies)
    remove_movies(movies, [movies[0]])
    assert movies == original
    
def test_remove_two_movies_at_once():
    a, b, c, d = movie("A"), movie("B"), movie("C"), movie("D")
    result = remove_movies([a, b, c, d], [b, d])
    assert names(result) == ["A", "C"]

# ---------- delete in the interface ----------
def confirm_delete(monkeypatch, answer=True):
    # Fake the "Are you sure?" popup
    monkeypatch.setattr(boxdlist.messagebox, "askyesno",
                        lambda *args, **kwargs: answer)

def test_delete_selected_updates_list_and_csv(app, movies, tmp_path, monkeypatch):
    path = str(tmp_path / "w.csv")
    save_movies(path, movies)
    monkeypatch.setattr(boxdlist, "read_last_path", lambda: path)
    confirm_delete(monkeypatch)
    app.set_movies(movies)
    app.table.selection_set("1")   # no sorting, so row 1 is Blade Runner
    app.delete_selected()
    assert "Blade Runner" not in table_names(app)
    assert app.counter.cget("text") == "3 / 3"
    assert "Blade Runner" not in names(load_movies(path)[0])

def test_delete_selected_with_filter_keeps_the_other_movies_in_csv(
        app, movies, tmp_path, monkeypatch):
    # The CSV must keep the hidden movies, not only the visible ones
    path = str(tmp_path / "w.csv")
    save_movies(path, movies)
    monkeypatch.setattr(boxdlist, "read_last_path", lambda: path)
    confirm_delete(monkeypatch)
    app.set_movies(movies)
    app.search.set("blade")
    app.update_list()
    app.table.selection_set("0")
    app.delete_selected()
    assert names(load_movies(path)[0]) == [
        "Amélie", "Cidade de Deus", "No Year"]

def test_delete_selected_cancel_keeps_everything(app, movies, monkeypatch):
    confirm_delete(monkeypatch, answer=False)
    saved = []
    monkeypatch.setattr(boxdlist, "read_last_path", lambda: "/tmp/w.csv")
    monkeypatch.setattr(boxdlist, "save_movies",
                        lambda path, items: saved.append(path))
    app.set_movies(movies)
    app.table.selection_set("0")
    app.delete_selected()
    assert saved == []
    assert len(app.movies) == 4


def test_delete_selected_without_selection_does_nothing(app, movies, monkeypatch):
    asked = []
    monkeypatch.setattr(boxdlist.messagebox, "askyesno",
                        lambda *args, **kwargs: asked.append(1))
    app.set_movies(movies)
    app.delete_selected()
    assert asked == []
    assert len(app.movies) == 4


def test_delete_selected_save_error_keeps_the_movie(app, movies, monkeypatch):
    errors = []
    def fail(path, items):
        raise OSError("disk full")
    confirm_delete(monkeypatch)
    monkeypatch.setattr(boxdlist, "read_last_path", lambda: "/tmp/w.csv")
    monkeypatch.setattr(boxdlist, "save_movies", fail)
    monkeypatch.setattr(boxdlist.messagebox, "showerror",
                        lambda *args, **kwargs: errors.append(args))
    app.set_movies(movies)
    app.table.selection_set("0")
    app.delete_selected()
    assert len(errors) == 1
    assert len(app.movies) == 4   # the list was not changed


def test_delete_selected_without_csv_still_removes_from_list(
        app, movies, monkeypatch):
    confirm_delete(monkeypatch)
    monkeypatch.setattr(boxdlist, "read_last_path", lambda: None)
    app.set_movies(movies)
    app.table.selection_set("0")
    app.delete_selected()
    assert "Amélie" not in table_names(app)

def test_delete_updates_decade_dropdown(app, movies, monkeypatch):
    confirm_delete(monkeypatch)
    monkeypatch.setattr(boxdlist, "read_last_path", lambda: None)
    app.set_movies(movies)
    assert "1980s (1)" in app.decade.cget("values")
    app.table.selection_set("1")   # Blade Runner, the only 1980s movie
    app.delete_selected()
    assert list(app.decade.cget("values")) == ["All", "2000s (2)"]

def test_delete_last_movie_of_selected_decade_resets_filter(
        app, movies, monkeypatch):
    confirm_delete(monkeypatch)
    monkeypatch.setattr(boxdlist, "read_last_path", lambda: None)
    app.set_movies(movies)
    app.decade.set("1980s")
    app.select_decade()
    app.update_list()
    assert table_names(app) == ["Blade Runner"]
    app.table.selection_set("0")
    app.delete_selected()
    assert app.decade.get() == "All"
    assert app.year_min.get() == ""
    assert len(table_names(app)) == 3


def test_delete_key_is_bound(app):
    assert app.table.bind("<Delete>") != ""
    
# ---------- count_new_movies ----------
def test_count_new_movies_same_lists(movies):
    assert count_new_movies(movies, movies) == 0


def test_count_new_movies_one_extra(movies):
    assert count_new_movies(movies[:3], movies) == 1


def test_count_new_movies_empty_old_list(movies):
    assert count_new_movies([], movies) == 4


def test_count_new_movies_ignores_removed(movies):
    # one removed, one added: only the added one counts
    assert count_new_movies(movies[:2], [movies[0], movies[2]]) == 1

def test_import_shows_new_movies_note(app, movies, tmp_path, monkeypatch):
    path = str(tmp_path / "w.csv")
    save_movies(path, movies)
    monkeypatch.setattr(boxdlist.filedialog, "askopenfilename",
                        lambda **kwargs: path)
    monkeypatch.setattr(boxdlist, "save_last_path", lambda p: None)
    monkeypatch.setattr(boxdlist.messagebox, "showwarning",
                        lambda *a, **k: None)   # "No Year" is incomplete
    app.set_movies(movies[:2])
    app.import_csv()
    assert app.new_label.cget("text") == "2 new movies since last time"

def test_first_import_shows_no_note(app, movies, tmp_path, monkeypatch):
    path = str(tmp_path / "w.csv")
    save_movies(path, movies)
    monkeypatch.setattr(boxdlist.filedialog, "askopenfilename",
                        lambda **kwargs: path)
    monkeypatch.setattr(boxdlist, "save_last_path", lambda p: None)
    monkeypatch.setattr(boxdlist.messagebox, "showwarning",
                        lambda *a, **k: None)
    app.import_csv()   # the app starts empty
    assert app.new_label.cget("text") == ""

def test_set_movies_clears_new_movies_note(app, movies):
    app.new_label.config(text="2 new movies since last time")
    app.set_movies(movies)
    assert app.new_label.cget("text") == ""
    
# ---------- drag and drop and import message ----------
def quiet_import(monkeypatch):
    # No real config write and no warning popups during imports
    monkeypatch.setattr(boxdlist, "save_last_path", lambda p: None)
    monkeypatch.setattr(boxdlist.messagebox, "showwarning",
                        lambda *a, **k: None)

def csv_file(tmp_path, items, name="w.csv"):
    # as_posix gives forward slashes, like tkdnd sends on Windows
    path = tmp_path / name
    save_movies(str(path), items)
    return path.as_posix()

def drop(app, text):
    # on_drop only reads event.data
    app.on_drop(SimpleNamespace(data=text))

def test_drop_csv_loads_movies(app, movies, tmp_path, monkeypatch):
    quiet_import(monkeypatch)
    drop(app, csv_file(tmp_path, movies))
    assert len(table_names(app)) == 4


def test_drop_accepts_uppercase_extension(app, movies, tmp_path, monkeypatch):
    quiet_import(monkeypatch)
    drop(app, csv_file(tmp_path, movies, name="W.CSV"))
    assert len(table_names(app)) == 4


def test_drop_path_with_spaces(app, movies, tmp_path, monkeypatch):
    quiet_import(monkeypatch)
    path = csv_file(tmp_path, movies, name="my watchlist.csv")
    # tkdnd wraps paths with spaces in braces
    drop(app, "{" + path + "}")
    assert len(table_names(app)) == 4


def test_drop_multiple_files_loads_only_the_first(app, movies, tmp_path, monkeypatch):
    quiet_import(monkeypatch)
    first = csv_file(tmp_path, movies[:2], name="a.csv")
    second = csv_file(tmp_path, movies, name="b.csv")
    drop(app, "{" + first + "} {" + second + "}")
    assert app.counter.cget("text") == "2 / 2"

def test_drop_non_csv_shows_message_and_keeps_list(app, movies, tmp_path, monkeypatch):
    shown = []
    monkeypatch.setattr(boxdlist.messagebox, "showinfo",
                        lambda *args, **kwargs: shown.append(args))
    app.set_movies(movies)
    drop(app, (tmp_path / "photo.png").as_posix())
    assert len(shown) == 1
    assert shown[0][1] == "Only CSV files can be dropped."
    assert len(app.movies) == 4


def test_drop_empty_data_does_nothing(app, movies, monkeypatch):
    shown = []
    monkeypatch.setattr(boxdlist.messagebox, "showinfo",
                        lambda *args, **kwargs: shown.append(args))
    app.set_movies(movies)
    drop(app, "")
    assert shown == []
    assert len(app.movies) == 4


def test_drop_invalid_csv_shows_error_and_keeps_list(app, movies, tmp_path, monkeypatch):
    errors = []
    monkeypatch.setattr(boxdlist.messagebox, "showerror",
                        lambda *args, **kwargs: errors.append(args))
    bad = tmp_path / "bad.csv"
    bad.write_text("Foo,Bar\n1,2\n", encoding="utf-8")   # wrong columns
    app.set_movies(movies)
    drop(app, bad.as_posix())
    assert len(errors) == 1
    assert len(app.movies) == 4


def test_load_path_shows_status_message(app, movies, tmp_path, monkeypatch):
    quiet_import(monkeypatch)
    warnings = []
    monkeypatch.setattr(boxdlist.messagebox, "showwarning",
                        lambda *args, **kwargs: warnings.append(args))
    app.status.config(text="")
    # first 3 movies are complete, so there is no warning
    app.load_path(csv_file(tmp_path, movies[:3]))
    assert app.status.cget("text") == "3 movies imported"
    assert warnings == []

def test_load_path_with_warning_has_no_status_message(app, movies, tmp_path, monkeypatch):
    quiet_import(monkeypatch)
    app.status.config(text="")
    # "No Year" is incomplete, so the warning popup is used instead
    app.load_path(csv_file(tmp_path, movies))
    assert app.status.cget("text") == ""

def test_new_movies_note_without_warning(app, movies, tmp_path, monkeypatch):
    quiet_import(monkeypatch)
    app.set_movies(movies[:2])
    app.load_path(csv_file(tmp_path, movies[:3]))   # all complete
    assert app.new_label.cget("text") == "1 new movie since last time"

def test_show_status_clears_itself(app, monkeypatch):
    scheduled = []
    # Capture the timer instead of waiting 4 seconds
    monkeypatch.setattr(app, "after",
                        lambda ms, func: scheduled.append((ms, func)) or "job")
    app._status_job = None
    app.show_status("hello")
    assert app.status.cget("text") == "hello"
    assert scheduled[0][0] == 3000
    scheduled[0][1]()   # run the clear function
    assert app.status.cget("text") == ""
# ---------- count decades ----------
def test_count_movies_by_decade(movies):
    # "No Year" is ignored, 2001 and 2002 share the 2000s
    assert count_movies_by_decade(movies) == {1980: 1, 2000: 2}
    
def test_update_decades_keeps_selected_decade(app, movies):
    app.set_movies(movies)
    app.decade.set("2000s (2)")
    app.select_decade()
    app.movies = remove_movies(app.movies, [movies[1]])
    app.update_decades()
    assert app.decade.get() == "2000s (2)"
    assert app.year_min.get() == "2000"

def test_update_decades_updates_count_of_selected_decade(app, movies):
    app.set_movies(movies)
    app.decade.set("2000s (2)")
    app.select_decade()
    app.movies = remove_movies(app.movies, [movies[2]])
    app.update_decades()
    assert app.decade.get() == "2000s (1)"
    assert app.year_min.get() == "2000"
    
# ---------- filter by dates ----------
TODAY = date(2024, 4, 1)

def test_filter_recent_without_days_returns_everything(movies):
    assert filter_recent(movies, None, TODAY) == movies


def test_filter_recent_30_days(movies):
    # limit is 2024-03-02, so Amélie (03-01) is just outside
    assert names(filter_recent(movies, 30, TODAY)) == ["No Year"]

def test_filter_recent_60_days(movies):
    # limit is 2024-02-01 (2024 is a leap year), only Blade Runner is older
    assert names(filter_recent(movies, 60, TODAY)) == [
        "Amélie", "Cidade de Deus", "No Year"]

def test_filter_recent_includes_the_limit_day():
    items = [movie("Edge", date="2024-03-02")]   # exactly 30 days ago
    assert filter_recent(items, 30, TODAY) == items


def test_filter_recent_ignores_missing_or_invalid_dates():
    items = [movie("Empty", date=""), movie("Broken", date="2024-13-45")]
    assert filter_recent(items, 365, TODAY) == []

def test_filter_recent_does_not_change_original_list(movies):
    original = list(movies)
    filter_recent(movies, 30, TODAY)
    assert movies == original

# ---------- recent filter in the interface ----------
def days_ago(n):
    # a date n days before today, as the CSV writes it
    return (date.today() - timedelta(days=n)).isoformat()

def recent_movies():
    # far from the 7, 30 and 365 day limits, so the tests never depend on the hour
    return [movie("New", date=days_ago(2)),
            movie("Month", date=days_ago(20)),
            movie("Old", date=days_ago(400))]

def test_recent_dropdown_lists_options(app):
    assert list(app.recent.cget("values")) == [
        "All", "Last 7 days", "Last 30 days", "Last year"]

def test_recent_filter_last_7_days(app):
    app.set_movies(recent_movies())
    app.recent.set("Last 7 days")
    app.update_list()
    assert table_names(app) == ["New"]

def test_recent_filter_last_30_days(app):
    app.set_movies(recent_movies())
    app.recent.set("Last 30 days")
    app.update_list()
    assert table_names(app) == ["New", "Month"]

def test_recent_filter_last_year(app):
    app.set_movies(recent_movies())
    app.recent.set("Last year")
    app.update_list()
    assert table_names(app) == ["New", "Month"]

def test_recent_filter_updates_counter(app):
    app.set_movies(recent_movies())
    app.recent.set("Last 7 days")
    app.update_list()
    assert app.counter.cget("text") == "1 / 3"

def test_recent_filter_combines_with_search(app):
    app.set_movies(recent_movies())
    app.recent.set("Last 30 days")
    app.search.set("mon")   # only "Month" has "mon" in the name
    app.update_list()
    assert table_names(app) == ["Month"]

def test_recent_filter_hides_movies_without_date(app):
    app.set_movies([movie("No Date", date=""), *recent_movies()])
    app.recent.set("Last year")
    app.update_list()
    assert "No Date" not in table_names(app)

def test_recent_all_keeps_movies_without_date(app):
    app.set_movies([movie("No Date", date=""), *recent_movies()])
    assert "No Date" in table_names(app)

def test_clear_filters_resets_recent(app):
    app.set_movies(recent_movies())
    app.recent.set("Last 7 days")
    app.update_list()
    app.clear_filters()
    assert app.recent.get() == "All"
    assert len(table_names(app)) == 3

def test_set_movies_resets_recent(app):
    # importing a new CSV starts without the old filter
    app.set_movies(recent_movies())
    app.recent.set("Last 7 days")
    app.set_movies(recent_movies())
    assert app.recent.get() == "All"

def test_recent_dropdown_is_bound(app):
    assert app.recent.bind("<<ComboboxSelected>>") != ""
    
# ---------- insert_movie ----------
def test_insert_movie_puts_it_at_the_position(movies):
    extra = movie("Extra")
    result = insert_movie(movies, extra, 1)
    assert names(result) == ["Amélie", "Extra", "Blade Runner",
                             "Cidade de Deus", "No Year"]

def test_insert_movie_past_the_end_appends(movies):
    extra = movie("Extra")
    assert insert_movie(movies, extra, 99)[-1] is extra

def test_insert_movie_does_not_change_original_list(movies):
    original = list(movies)
    insert_movie(movies, movie("Extra"), 0)
    assert movies == original

# ---------- undo delete in the interface ----------
def test_undo_delete_restores_list_and_csv(app, movies, tmp_path, monkeypatch):
    path = str(tmp_path / "w.csv")
    save_movies(path, movies)
    monkeypatch.setattr(boxdlist, "read_last_path", lambda: path)
    confirm_delete(monkeypatch)
    app.set_movies(movies)
    app.table.selection_set("1")   # Blade Runner
    app.delete_selected()
    assert "Blade Runner" not in names(app.movies)
    app.undo_delete()
    # same movies, in the same order as before
    assert names(app.movies) == names(movies)
    assert names(load_movies(path)[0]) == names(movies)
    assert app.status.cget("text") == "Restored 'Blade Runner'"

def test_undo_delete_with_filter_keeps_original_position(
        app, movies, monkeypatch):
    confirm_delete(monkeypatch)
    monkeypatch.setattr(boxdlist, "read_last_path", lambda: None)
    app.set_movies(movies)
    app.search.set("cidade")
    app.update_list()
    app.table.selection_set("0")   # the only visible movie
    app.delete_selected()
    app.undo_delete()
    assert names(app.movies) == names(movies)

def test_delete_shows_undo_hint(app, movies, monkeypatch):
    confirm_delete(monkeypatch)
    monkeypatch.setattr(boxdlist, "read_last_path", lambda: None)
    app.set_movies(movies)
    app.table.selection_set("0")
    app.delete_selected()
    assert app.status.cget("text") == "Deleted 'Amélie' (Ctrl+Z to undo)"

def test_undo_without_delete_does_nothing(app, movies):
    app.set_movies(movies)
    app.undo_delete()
    assert len(app.movies) == 4

def test_undo_only_works_once(app, movies, monkeypatch):
    confirm_delete(monkeypatch)
    monkeypatch.setattr(boxdlist, "read_last_path", lambda: None)
    app.set_movies(movies)
    app.table.selection_set("0")
    app.delete_selected()
    app.undo_delete()
    app.undo_delete()   # nothing left to undo, must not add it twice
    assert len(app.movies) == 4

def test_undo_save_error_keeps_the_undo_available(app, movies, monkeypatch):
    errors = []
    confirm_delete(monkeypatch)
    monkeypatch.setattr(boxdlist, "read_last_path", lambda: None)
    app.set_movies(movies)
    app.table.selection_set("0")
    app.delete_selected()
    # now make the CSV fail, only for the undo
    def fail(path, items):
        raise OSError("disk full")
    monkeypatch.setattr(boxdlist, "read_last_path", lambda: "/tmp/w.csv")
    monkeypatch.setattr(boxdlist, "save_movies", fail)
    monkeypatch.setattr(boxdlist.messagebox, "showerror",
                        lambda *args, **kwargs: errors.append(args))
    app.undo_delete()
    assert len(errors) == 1
    assert len(app.movies) == 3          # the movie was not restored
    assert app.last_deleted is not None  # and the user can try again

def test_set_movies_clears_undo(app, movies, monkeypatch):
    confirm_delete(monkeypatch)
    monkeypatch.setattr(boxdlist, "read_last_path", lambda: None)
    app.set_movies(movies)
    app.table.selection_set("0")
    app.delete_selected()
    app.set_movies(movies)   # like importing a new CSV
    assert app.last_deleted is None

def test_ctrl_z_shortcuts_undo_delete(app, monkeypatch):
    called = []
    monkeypatch.setattr(app, "undo_delete", lambda: called.append(1))
    # fixed focus, so the test does not depend on earlier tests
    monkeypatch.setattr(app, "focus_get", lambda: app.table)
    press(app, "<Control-z>")
    assert len(called) == 1
    press(app, "<Control-Z>")
    assert len(called) == 2

def test_ctrl_z_in_text_box_does_not_undo(app, monkeypatch):
    called = []
    monkeypatch.setattr(app, "undo_delete", lambda: called.append(1))
    monkeypatch.setattr(app, "focus_get", lambda: app.search_entry)
    app.on_undo_key()
    assert called == []

def test_ctrl_z_in_dropdown_does_not_undo(app, monkeypatch):
    called = []
    monkeypatch.setattr(app, "undo_delete", lambda: called.append(1))
    monkeypatch.setattr(app, "focus_get", lambda: app.decade)
    app.on_undo_key()
    assert called == []
    
def test_delete_several_movies_asks_once_and_removes_all(
        app, movies, tmp_path, monkeypatch):
    path = str(tmp_path / "w.csv")
    save_movies(path, movies)
    monkeypatch.setattr(boxdlist, "read_last_path", lambda: path)
    asked = []
    monkeypatch.setattr(boxdlist.messagebox, "askyesno",
                        lambda *args, **kwargs: asked.append(args) or True)
    app.set_movies(movies)
    app.table.selection_set("0", "2")   # Amélie and Cidade de Deus
    app.delete_selected()
    assert len(asked) == 1               # one question for both
    assert names(app.movies) == ["Blade Runner", "No Year"]
    assert names(load_movies(path)[0]) == ["Blade Runner", "No Year"]
    assert app.status.cget("text") == "Deleted 2 movies (Ctrl+Z to undo)"


def test_undo_several_movies_restores_original_order(
        app, movies, tmp_path, monkeypatch):
    path = str(tmp_path / "w.csv")
    save_movies(path, movies)
    monkeypatch.setattr(boxdlist, "read_last_path", lambda: path)
    confirm_delete(monkeypatch)
    app.set_movies(movies)
    app.table.selection_set("1", "3")   # Blade Runner and No Year
    app.delete_selected()
    app.undo_delete()
    assert names(app.movies) == names(movies)
    assert names(load_movies(path)[0]) == names(movies)
    assert app.status.cget("text") == "Restored 2 movies"


def test_undo_several_movies_with_filter_keeps_positions(
        app, movies, monkeypatch):
    confirm_delete(monkeypatch)
    monkeypatch.setattr(boxdlist, "read_last_path", lambda: None)
    app.set_movies(movies)
    app.search.set("de")   # shows only Blade Runner and Cidade de Deus
    app.update_list()
    app.table.selection_set(*app.table.get_children())
    app.delete_selected()
    app.undo_delete()
    assert names(app.movies) == names(movies)
    
# ---------- drag to select ----------
def mouse(y, state=0):
    # on_press and on_drag only read y and state
    return SimpleNamespace(x=10, y=y, state=state)

def fake_rows(app, monkeypatch):
    # y = 0 is row "0", y = 1 is row "1", and so on; anything else is blank
    monkeypatch.setattr(app.table, "identify_row",
                        lambda y: str(y) if y in (0, 1, 2, 3) else "")

def test_drag_selects_the_rows_between(app, movies, monkeypatch):
    app.set_movies(movies)
    fake_rows(app, monkeypatch)
    app.on_press(mouse(0))
    app.on_drag(mouse(2))
    assert set(app.table.selection()) == {"0", "1", "2"}

def test_drag_upwards_also_works(app, movies, monkeypatch):
    app.set_movies(movies)
    fake_rows(app, monkeypatch)
    app.on_press(mouse(3))
    app.on_drag(mouse(1))
    assert set(app.table.selection()) == {"1", "2", "3"}

def test_drag_back_shrinks_the_selection(app, movies, monkeypatch):
    app.set_movies(movies)
    fake_rows(app, monkeypatch)
    app.on_press(mouse(0))
    app.on_drag(mouse(3))
    app.on_drag(mouse(1))
    assert set(app.table.selection()) == {"0", "1"}

def test_drag_started_outside_the_rows_does_nothing(app, movies, monkeypatch):
    app.set_movies(movies)
    fake_rows(app, monkeypatch)
    app.table.selection_set("3")
    app.on_press(mouse(99))   # blank area or header
    app.on_drag(mouse(1))
    assert app.table.selection() == ("3",)

def test_drag_with_ctrl_is_left_alone(app, movies, monkeypatch):
    app.set_movies(movies)
    fake_rows(app, monkeypatch)
    app.table.selection_set("3")
    app.on_press(mouse(0, state=0x4))   # Ctrl held
    app.on_drag(mouse(1))
    assert app.table.selection() == ("3",)

def test_drag_over_blank_area_keeps_the_selection(app, movies, monkeypatch):
    app.set_movies(movies)
    fake_rows(app, monkeypatch)
    app.on_press(mouse(0))
    app.on_drag(mouse(2))
    app.on_drag(mouse(99))   # mouse went below the last row
    assert set(app.table.selection()) == {"0", "1", "2"}
    
# ---------- open several links ----------
def test_open_link_opens_every_selected_movie(app, monkeypatch):
    opened = []
    monkeypatch.setattr(boxdlist.webbrowser, "open",
                        lambda url: opened.append(url))
    items = [movie("A", url="https://boxd.it/a"),
             movie("B", url="https://boxd.it/b")]
    app.set_movies(items)
    app.table.selection_set("0", "1")
    app.open_link()
    assert opened == ["https://boxd.it/a", "https://boxd.it/b"]
    
def fake_browser(monkeypatch):
    # Replaces webbrowser.open so no real page opens; returns the list of links
    opened = []
    monkeypatch.setattr(boxdlist.webbrowser, "open",
                        lambda url: opened.append(url))
    return opened


def linked_movies(count):
    # Movies M0, M1, ... that all have a link
    return [movie(f"M{i}", url=f"https://boxd.it/{i}") for i in range(count)]


def select_all_rows(app):
    app.table.selection_set(*app.table.get_children())


def test_open_link_skips_movies_without_link(app, monkeypatch):
    opened = fake_browser(monkeypatch)
    app.set_movies([movie("A", url="https://boxd.it/a"),
                    movie("B", url=""),
                    movie("C", url="https://boxd.it/c")])
    select_all_rows(app)
    app.open_link()
    assert opened == ["https://boxd.it/a", "https://boxd.it/c"]


def test_open_link_with_no_links_shows_message(app, monkeypatch):
    opened = fake_browser(monkeypatch)
    shown = []
    monkeypatch.setattr(boxdlist.messagebox, "showinfo",
                        lambda *args, **kwargs: shown.append(args))
    app.set_movies([movie("A", url=""), movie("B", url="")])
    select_all_rows(app)
    app.open_link()
    assert opened == []
    assert len(shown) == 1
    assert shown[0][1] == "None of these movies has a link."


def test_open_link_many_pages_cancelled_opens_nothing(app, monkeypatch):
    opened = fake_browser(monkeypatch)
    asked = []
    monkeypatch.setattr(boxdlist.messagebox, "askyesno",
                        lambda *args, **kwargs: asked.append(args) or False)
    app.set_movies(linked_movies(6))   # one more than the limit
    select_all_rows(app)
    app.open_link()
    assert len(asked) == 1
    assert "6" in asked[0][1]   # the question shows how many pages
    assert opened == []


def test_open_link_many_pages_confirmed_opens_all(app, monkeypatch):
    opened = fake_browser(monkeypatch)
    confirm_delete(monkeypatch, answer=True)   # fakes any yes/no popup
    app.set_movies(linked_movies(6))
    select_all_rows(app)
    app.open_link()
    assert len(opened) == 6


def test_open_link_at_the_limit_does_not_ask(app, monkeypatch):
    opened = fake_browser(monkeypatch)
    asked = []
    monkeypatch.setattr(boxdlist.messagebox, "askyesno",
                        lambda *args, **kwargs: asked.append(args) or True)
    app.set_movies(linked_movies(boxdlist.MAX_OPEN_AT_ONCE))
    select_all_rows(app)
    app.open_link()
    assert asked == []   # exactly 5 pages: no question
    assert len(opened) == boxdlist.MAX_OPEN_AT_ONCE
    
# ---------- escape and ctrl backspace ----------
def test_clear_selection_removes_selection(app, movies):
    app.set_movies(movies)
    app.table.selection_set("1")
    app.clear_selection()
    assert app.table.selection() == ()

def test_clear_selection_keeps_the_filters(app, movies):
    app.set_movies(movies)
    app.search.set("blade")
    app.update_list()
    app.table.selection_set("0")
    app.clear_selection()
    assert app.search.get() == "blade"
    assert len(table_names(app)) == 1

def test_escape_shortcut_clears_selection(app, monkeypatch):
    called = []
    monkeypatch.setattr(app, "clear_selection", lambda: called.append(1))
    press(app, "<Escape>")
    assert len(called) == 1

def test_clear_selection_leaves_the_search_box(app):
    press(app, "<Control-f>")
    assert app.focus_get() is app.search_entry
    app.clear_selection()
    assert app.focus_get() is app.table
    assert not app.search_entry.selection_present()

def test_ctrl_backspace_shortcut_clears_filters(app, monkeypatch):
    called = []
    monkeypatch.setattr(app, "clear_filters", lambda: called.append(1))
    press(app, "<Control-BackSpace>")
    assert len(called) == 1
    
# ---------- selection counter ----------    
def test_counter_shows_selected_count(app, movies):
    app.set_movies(movies)
    app.table.selection_set("0", "1")
    app.update()   # lets Tk process the selection event
    assert app.counter.cget("text") == "4 / 4 (2 selected)"

def test_counter_selected_count_goes_away(app, movies):
    app.set_movies(movies)
    app.table.selection_set("0", "1")
    app.update()
    app.table.selection_remove("0", "1")
    app.update()
    # nothing selected, so the note must disappear
    assert app.counter.cget("text") == "4 / 4"
    
# ---------- filter_complete ----------
def test_filter_complete_keeps_only_complete_movies(movies):
    # "No Year" is the only incomplete movie in the fixture
    assert names(filter_complete(movies)) == [
        "Amélie", "Blade Runner", "Cidade de Deus"]

def test_filter_complete_removes_movies_missing_any_field():
    items = [movie("Full"),
             movie("No Date", date=""),
             movie("No Link", url=""),
             movie("No Year", year="")]
    assert names(filter_complete(items)) == ["Full"]

def test_filter_complete_does_not_change_original_list(movies):
    original = list(movies)
    filter_complete(movies)
    assert movies == original

# ---------- complete filter in the interface ----------
def test_complete_only_hides_incomplete_movies(app, movies):
    app.set_movies(movies)
    app.complete_only.set(True)
    app.update_list()
    assert "No Year" not in table_names(app)
    assert app.counter.cget("text") == "3 / 4"

def test_complete_only_off_shows_everything(app, movies):
    app.set_movies(movies)
    assert "No Year" in table_names(app)

def test_complete_only_combines_with_search(app, movies):
    app.set_movies(movies)
    app.complete_only.set(True)
    app.search.set("de")   # "Blade Runner" and "Cidade de Deus", both complete
    app.update_list()
    assert table_names(app) == ["Blade Runner", "Cidade de Deus"]

def test_clear_filters_unchecks_complete_only(app, movies):
    app.set_movies(movies)
    app.complete_only.set(True)
    app.update_list()
    app.clear_filters()
    assert app.complete_only.get() is False
    assert len(table_names(app)) == 4

def test_set_movies_unchecks_complete_only(app, movies):
    # importing a new CSV starts without the old filter
    app.set_movies(movies)
    app.complete_only.set(True)
    app.set_movies(movies)
    assert app.complete_only.get() is False
    
# ---------- initial_sort ----------
def test_initial_sort_defaults_to_oldest_added_first():
    assert initial_sort({}) == ("date", False)

def test_initial_sort_without_saved_column_ignores_direction():
    assert initial_sort({"reverse_order": True}) == ("date", False)

def test_initial_sort_null_column_uses_default():
    # on_close saves null when the user never clicked a header
    assert initial_sort({"sort_column": None}) == ("date", False)

def test_initial_sort_invalid_column_uses_default():
    assert initial_sort({"sort_column": "banana", "reverse_order": True}) == ("date", False)

def test_initial_sort_keeps_the_saved_choice():
    config = {"sort_column": "name", "reverse_order": True}
    assert initial_sort(config) == ("name", True)
    
# ---------- count_duplicates ----------
def test_count_duplicates_without_repeats(movies):
    assert count_duplicates(movies) == 0

def test_count_duplicates_one_extra_copy():
    assert count_duplicates([movie("A"), movie("A")]) == 1

def test_count_duplicates_counts_only_the_extra_copies():
    # the same movie 3 times means 2 extra copies
    assert count_duplicates([movie("A"), movie("A"), movie("A")]) == 2

def test_count_duplicates_same_name_different_year_is_not_a_duplicate():
    # remakes share a name but are different movies
    assert count_duplicates([movie("A", "2000"), movie("A", "2001")]) == 0

def test_count_duplicates_empty_list():
    assert count_duplicates([]) == 0

# ---------- duplicates in the import ----------
def test_import_with_duplicates_shows_warning(app, tmp_path, monkeypatch):
    quiet_import(monkeypatch)
    warnings = []
    monkeypatch.setattr(boxdlist.messagebox, "showwarning",
                        lambda *args, **kwargs: warnings.append(args))
    app.status.config(text="")
    # both movies are complete, so only the duplicate can trigger the warning
    app.load_path(csv_file(tmp_path, [movie("A"), movie("A")]))
    assert len(warnings) == 1
    assert "1 duplicate" in warnings[0][1]
    assert app.status.cget("text") == ""   # the status message is not used

def test_import_without_duplicates_shows_no_warning(app, tmp_path, monkeypatch):
    quiet_import(monkeypatch)
    warnings = []
    monkeypatch.setattr(boxdlist.messagebox, "showwarning",
                        lambda *args, **kwargs: warnings.append(args))
    app.load_path(csv_file(tmp_path, [movie("A"), movie("B")]))
    assert warnings == []
    
# ---------- format_runtime ----------
@pytest.mark.parametrize("minutes, expected", [
    (122, "2h 02min"),    # hours and minutes, minutes get a leading zero
    (120, "2h 00min"),    # exact hours
    (60, "1h 00min"),     # exactly one hour
    (45, "45min"),        # less than an hour: no "0h"
    (1, "1min"),          # smallest valid value
    (0, ""),              # TMDB sends 0 when it does not know
    (-5, ""),             # negative makes no sense
    (None, ""),           # TMDB sends null when it does not know
    ("122", ""),          # text is not trusted
    (122.0, ""),          # a float is not a whole number of minutes
    (True, ""),           # True counts as 1 in Python, but it is not a duration
])
def test_format_runtime(minutes, expected):
    assert format_runtime(minutes) == expected


# ---------- details_line ----------
@pytest.mark.parametrize("details, expected", [
    ({"genres": ["Comedy", "Romance"], "runtime": 122},
     "Comedy, Romance · 2h 02min"),            # everything is there
    ({"genres": [], "runtime": 122}, "2h 02min"),          # no genres
    ({"genres": ["Drama"], "runtime": None}, "Drama"),     # no runtime
    ({"genres": ["Drama"], "runtime": 0}, "Drama"),        # runtime 0 counts as missing
    ({"genres": [1, 2], "runtime": 60}, "1h 00min"),       # genres that are not text are ignored
    ({"genres": ["Drama", 3], "runtime": 90},
     "Drama · 1h 30min"),                      # only the text genres are kept
    ({"genres": "Drama", "runtime": 90}, "1h 30min"),      # genres should be a list
    ({"runtime": 45}, "45min"),                # genres key missing
    ({"genres": ["Drama"]}, "Drama"),          # runtime key missing
    ({}, ""),                                  # nothing at all
])
def test_details_line(details, expected):
    assert details_line(details) == expected
    
# ---------- details panel ----------
DETAILS = {"genres": ["Comedy"], "runtime": 122, "overview": "A story."}
DETAILS_WITH_ID = {**DETAILS, "imdb_id": "tt0000001", "poster_path": None}

def fake_threads(monkeypatch):
    # Replaces threading inside boxdlist, so on_select never starts a real
    # thread. Returns the list of threads that would have been started.
    started = []
    class FakeThread:
        def __init__(self, target=None, args=(), daemon=None):
            self.target = target
            self.args = args
        def start(self):
            started.append(self)
    monkeypatch.setattr(boxdlist, "threading", SimpleNamespace(Thread=FakeThread))
    return started

def select_row(app, iid="0"):
    app.table.selection_set(iid)
    app.on_select()   # called directly, so the test does not wait for Tk events

def panel_texts(app):
    return (app.details_title.cget("text"),
            app.details_meta.cget("text"),
            app.details_overview.cget("text"))

# ---------- show_details, show_message, clear_details ----------
def test_show_details_fills_the_panel(app):
    app.show_details(movie("Amélie", "2001"),
                     {"genres": ["Comedy", "Romance"], "runtime": 122,
                      "overview": "  A story.  "})
    assert panel_texts(app) == ("Amélie (2001)",
                                "Comedy, Romance · 2h 02min",
                                "A story.")   # outer spaces are removed

def test_show_details_without_year_has_no_parentheses(app):
    app.show_details(movie("Amélie", year=""), DETAILS)
    assert app.details_title.cget("text") == "Amélie"

def test_show_details_without_details_shows_no_synopsis(app):
    app.show_details(movie("Amélie", "2001"), None)
    assert panel_texts(app) == ("Amélie (2001)", "", "No synopsis available.")

@pytest.mark.parametrize("overview", ["", "   ", None, 123])
def test_show_details_empty_or_invalid_synopsis(app, overview):
    app.show_details(movie("Amélie"), {"genres": ["Comedy"], "overview": overview})
    assert app.details_overview.cget("text") == "No synopsis available."

def test_show_message_replaces_the_old_details(app):
    app.show_details(movie("Amélie", "2001"), DETAILS)
    app.show_message(movie("Blade Runner", "1982"), "Loading...")
    # the genres of the old movie must not stay under the new title
    assert panel_texts(app) == ("Blade Runner (1982)", "", "Loading...")

def test_clear_details_empties_everything(app):
    app.show_details(movie("Amélie", "2001"), DETAILS)
    app.clear_details()
    assert panel_texts(app) == ("", "", "")

# ---------- on_select ----------
def test_select_one_movie_shows_skeleton_and_starts_a_request(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    assert panel_texts(app) == ("Amélie (2001)", "", "")
    assert app.skeleton.winfo_manager() == "pack"   # the grey bars are on screen
    assert app.details_target is app.visible[0]
    assert len(started) == 1
    assert started[0].target == app._details_worker
    assert started[0].args[0] is app.visible[0]

def test_select_a_cached_movie_skips_the_request(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.set_movies(movies)
    app.details_cache[boxdlist.movie_key(app.visible[0])] = DETAILS
    select_row(app, "0")
    assert panel_texts(app) == ("Amélie (2001)", "Comedy · 2h 02min", "A story.")
    assert started == []   # no network needed

def test_select_several_movies_empties_the_panel(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    app.table.selection_set("0", "1")
    app.on_select()
    assert app.details_target is None
    assert panel_texts(app) == ("", "", "")

def test_deselecting_empties_the_panel(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    app.clear_selection()
    app.on_select()
    assert app.details_target is None
    assert panel_texts(app) == ("", "", "")

def test_select_still_updates_the_counter(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    assert app.counter.cget("text") == "4 / 4 (1 selected)"

# ---------- _on_details_result ----------
def test_result_success_shows_details_and_caches_them(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    app._on_details_result(app.visible[0], DETAILS)
    assert panel_texts(app) == ("Amélie (2001)", "Comedy · 2h 02min", "A story.")
    assert app.details_cache[boxdlist.movie_key(app.visible[0])] == DETAILS

def test_result_failure_shows_a_message_and_is_not_cached(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    app._on_details_result(app.visible[0], None)
    assert panel_texts(app) == ("Amélie (2001)", "", "Could not load details.")
    assert app.details_cache == {}   # a failure must be tried again next time

def test_late_success_keeps_the_panel_but_is_cached(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "1")   # the user is now looking at Blade Runner
    app._on_details_result(app.visible[0], DETAILS)   # Amélie answers late
    assert panel_texts(app) == ("Blade Runner (1982)", "", "")
    assert app.skeleton.winfo_manager() == "pack"   # Blade Runner is still loading
    # the answer is not lost: selecting Amélie later is instant
    assert boxdlist.movie_key(app.visible[0]) in app.details_cache

def test_late_failure_does_not_touch_the_panel(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "1")
    app._on_details_result(app.visible[0], None)
    assert panel_texts(app) == ("Blade Runner (1982)", "", "")
    assert app.details_cache == {}

def test_result_with_nothing_selected_keeps_the_panel_empty(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    app.clear_selection()
    app.on_select()   # the user deselected before the answer came
    app._on_details_result(app.visible[0], DETAILS)
    assert panel_texts(app) == ("", "", "")
    assert boxdlist.movie_key(app.visible[0]) in app.details_cache

# ---------- _details_worker ----------
def test_details_worker_hands_the_result_to_the_main_thread(app, movies, monkeypatch):
    asked = []
    def fake_fetch(name, year):
        asked.append((name, year))
        return DETAILS
    monkeypatch.setattr(boxdlist, "fetch_movie_details", fake_fetch)
    scheduled = []
    # capture after() instead of waiting for Tk to run it
    monkeypatch.setattr(app, "after",
                        lambda ms, func, *args: scheduled.append((ms, func, args)))
    app._details_worker(movies[0])
    assert asked == [("Amélie", "2001")]
    assert scheduled == [(0, app._on_details_result, (movies[0], DETAILS))]
    
# ---------- panel visibility ----------
def test_panel_is_hidden_when_nothing_is_selected(app, movies):
    app.set_movies(movies)
    assert app.details.winfo_manager() == ""

def test_selecting_one_movie_shows_the_panel(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    assert app.details.winfo_manager() == "pack"

def test_deselecting_hides_the_panel(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    app.clear_selection()
    app.on_select()
    assert app.details.winfo_manager() == ""

def test_rebuilding_the_table_hides_the_panel(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    app.update_list()   # same as typing in the search box: the selection is lost
    assert app.details.winfo_manager() == ""
    assert app.details_target is None

def test_panel_comes_back_on_the_right_of_the_scrollbar(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    app.clear_selection()
    app.on_select()
    select_row(app, "1")
    # pack order decides the position: panel, scrollbar, then the table
    assert app.table.master.pack_slaves() == [app.details, app.scrollbar, app.table]
    
# ---------- plan_summary ----------
@pytest.mark.parametrize("total, lines, expected", [
    (2, 20, (True, 2)),     # plenty of space: all movies, with details
    (2, 14, (True, 2)),     # exact fit (2 movies x 6 lines + 2 header lines)
    (3, 20, (True, 3)),     # exact fit again
    (3, 19, (False, 3)),    # one line short: names only
    (10, 22, (True, 3)),    # only 3 fit with details, the rest is "+ N more"
    (4, 17, (False, 4)),    # fewer than 3 would fit with details: names only
    (2, 8, (False, 2)),     # small panel: names only
    (10, 12, (False, 10)),  # names only, all of them fit
    (30, 12, (False, 9)),   # names only, one line is kept for "+ N more"
    (5, 1, (False, 0)),     # almost no space at all
])
def test_plan_summary(total, lines, expected):
    assert boxdlist.plan_summary(total, lines) == expected


# ---------- build_summary ----------
def test_build_summary_names_only(movies):
    lines = boxdlist.build_summary(movies[:3], 3, False, 30, {}, set())
    assert lines == [("3 movies selected", "header"), ("", ""),
                     ("Amélie (2001)", "title"),
                     ("Blade Runner (1982)", "title"),
                     ("Cidade de Deus (2002)", "title")]

def test_build_summary_without_year_has_no_parentheses():
    lines = boxdlist.build_summary([movie("Amélie", year="")], 1, False, 30, {}, set())
    assert lines[2] == ("Amélie", "title")

def test_build_summary_with_details(movies):
    cache = {boxdlist.movie_key(movies[0]):
             {"genres": ["Comedy"], "runtime": 122, "overview": "A story."}}
    lines = boxdlist.build_summary(movies[:2], 2, True, 30, cache, set())
    assert lines[2:8] == [("Amélie (2001)", "title"),
                          ("Comedy · 2h 02min", "meta"),
                          ("", "meta"),   # no rating yet, but the line is kept
                          ("A story.", "overview"), ("", "overview"),
                          ("", "")]
    # the second movie has no details yet, but takes the same number of lines
    assert lines[8:] == [("Blade Runner (1982)", "title"), ("", "meta"),
                         ("", "meta"), ("", "overview"), ("", "overview"),
                         ("", "")]

def test_build_summary_shows_skeleton_for_movies_in_progress(movies):
    loading = {boxdlist.movie_key(movies[0])}
    lines = boxdlist.build_summary(movies[:1], 1, True, 30, {}, loading)
    # 4 grey lines under the title, then a blank line: 6 lines in total
    assert [style for _, style in lines[3:7]] == ["skeleton"] * 4
    assert lines[3][0] == boxdlist.skeleton_line(30, 0.6)
    assert len(lines) == boxdlist.SUMMARY_HEADER_LINES + boxdlist.DETAIL_LINES

def test_build_summary_adds_a_more_line(movies):
    lines = boxdlist.build_summary(movies, 2, False, 30, {}, set())
    assert lines[-1] == ("+ 2 more", "meta")
    assert len([style for _, style in lines if style == "title"]) == 2

def test_build_summary_cuts_a_long_synopsis_to_two_lines(movies):
    cache = {boxdlist.movie_key(movies[0]): {"overview": "word " * 40}}
    lines = boxdlist.build_summary(movies[:1], 1, True, 20, cache, set())
    overview = [text for text, style in lines if style == "overview"]
    assert len(overview) == 2
    assert overview[1].endswith("...")
    assert all(len(text) <= 20 for text in overview)

def test_build_summary_shortens_a_long_title():
    long_movie = movie("The Extraordinarily Long Movie Title Of All Time", "2001")
    lines = boxdlist.build_summary([long_movie], 1, False, 20, {}, set())
    assert lines[2][0].endswith("...")
    assert len(lines[2][0]) <= 20


# ---------- several movies selected, in the interface ----------
def set_space(app, monkeypatch, lines=40, width=30):
    # the test window is hidden, so it has no real size: fake it
    monkeypatch.setattr(app, "summary_capacity", lambda: lines)
    monkeypatch.setattr(app, "summary_width", lambda: width)

def summary_text(app):
    return app.summary.get("1.0", "end")

def select_two(app):
    app.table.selection_set("0", "1")
    app.on_select()

def test_selecting_several_movies_keeps_the_panel(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    set_space(app, monkeypatch)
    app.set_movies(movies)
    select_two(app)
    assert app.details.winfo_manager() == "pack"

def test_select_several_movies_shows_the_list(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    set_space(app, monkeypatch)
    app.set_movies(movies)
    select_two(app)
    assert app.summary.winfo_manager() == "pack"
    assert app.single_view.winfo_manager() == ""
    assert app.summary_movies == [app.visible[0], app.visible[1]]
    assert app.details_target is None
    text = summary_text(app)
    assert "2 movies selected" in text
    assert "Amélie (2001)" in text
    assert "Blade Runner (1982)" in text

def test_list_follows_the_order_of_the_table(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    set_space(app, monkeypatch)
    app.set_movies(movies)
    app.table.selection_set("2", "0")   # selected in the "wrong" order
    app.on_select()
    assert app.summary_movies == [app.visible[0], app.visible[2]]

def test_list_requests_details_once_per_movie(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    set_space(app, monkeypatch, lines=40)
    app.set_movies(movies)
    select_two(app)
    assert len(started) == 2
    assert len(app.details_inflight) == 2
    assert "█" in summary_text(app)
    app.render_summary()   # drawing again must not ask again
    assert len(started) == 2

def test_list_with_little_space_asks_for_nothing(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    set_space(app, monkeypatch, lines=6)   # names only
    app.set_movies(movies)
    select_two(app)
    assert started == []
    assert "█" not in summary_text(app)
    assert "Amélie (2001)" in summary_text(app)

def test_list_skips_movies_that_are_already_cached(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    set_space(app, monkeypatch, lines=40)
    app.set_movies(movies)
    app.details_cache[boxdlist.movie_key(app.visible[0])] = DETAILS
    select_two(app)
    assert len(started) == 1   # only the second movie needs a request
    assert "Comedy · 2h 02min" in summary_text(app)

def test_answer_refreshes_the_list(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    set_space(app, monkeypatch, lines=40)
    app.set_movies(movies)
    select_two(app)
    app._on_details_result(app.visible[0], DETAILS)
    assert "Comedy · 2h 02min" in summary_text(app)
    assert boxdlist.movie_key(app.visible[0]) not in app.details_inflight

def test_failed_details_are_not_asked_again_while_drawing(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    set_space(app, monkeypatch, lines=40)
    app.set_movies(movies)
    select_two(app)
    app._on_details_result(app.visible[0], None)
    assert boxdlist.movie_key(app.visible[0]) in app.details_failed
    assert len(started) == 2   # the failed movie was not requested again

def test_a_new_selection_retries_failed_details(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    set_space(app, monkeypatch, lines=40)
    app.set_movies(movies)
    select_two(app)
    app._on_details_result(app.visible[0], None)
    app.on_select()   # the selection changed (even to the same movies)
    assert len(started) == 3

def test_going_back_to_one_movie_shows_the_single_view(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    set_space(app, monkeypatch)
    app.set_movies(movies)
    select_two(app)
    select_row(app, "0")
    assert app.single_view.winfo_manager() == "pack"
    assert app.summary.winfo_manager() == ""
    assert app.summary_movies == []

def test_deselecting_everything_hides_the_panel_and_the_list(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    set_space(app, monkeypatch)
    app.set_movies(movies)
    select_two(app)
    app.clear_selection()
    app.on_select()
    assert app.details.winfo_manager() == ""
    assert app.summary_movies == []

# ---------- movies_to_fetch ----------
def test_movies_to_fetch_skips_movies_in_the_cache(movies):
    cache = {boxdlist.movie_key(movies[0]): {"imdb_id": "tt0000001", "poster_path": None}}
    result = boxdlist.movies_to_fetch(movies, cache, set())
    assert names(result) == ["Blade Runner", "Cidade de Deus", "No Year"]

def test_movies_to_fetch_skips_movies_already_on_their_way(movies):
    skip = {boxdlist.movie_key(movies[1])}
    result = boxdlist.movies_to_fetch(movies, {}, skip)
    assert "Blade Runner" not in names(result)
    assert len(result) == 3

def test_movies_to_fetch_returns_duplicates_only_once():
    first, second = movie("Same"), movie("Same")
    result = boxdlist.movies_to_fetch([first, second], {}, set())
    assert len(result) == 1
    assert result[0] is first   # the first copy is the one kept

def test_movies_to_fetch_keeps_remakes():
    # same name, different year: they are different movies
    items = [movie("A", "2000"), movie("A", "2001")]
    assert len(boxdlist.movies_to_fetch(items, {}, set())) == 2

def test_movies_to_fetch_does_not_change_its_inputs(movies):
    cache = {boxdlist.movie_key(movies[0]): {}}
    skip = {boxdlist.movie_key(movies[1])}
    original = list(movies)
    boxdlist.movies_to_fetch(movies, cache, skip)
    assert movies == original
    assert len(cache) == 1
    assert len(skip) == 1

def test_movies_to_fetch_with_no_movies():
    assert boxdlist.movies_to_fetch([], {}, set()) == []

def http_error(code, body=b""):
    # urlopen raises HTTPError, which is a kind of OSError
    return urllib.error.HTTPError("https://x", code, "msg", None, io.BytesIO(body))

def raises(error):
    # Fake urlopen that always fails with 'error'
    def fake(url, timeout=None):
        raise error
    return fake

def test_fetch_movie_details_not_found_returns_the_marker(monkeypatch):
    error = http_error(404, b'{"error": "Not found"}')
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen", raises(error))
    result = boxdlist.fetch_movie_details("zzzxqwv", "")
    assert result == boxdlist.NOT_FOUND

def test_fetch_movie_details_not_found_is_a_copy(monkeypatch):
    error = http_error(404, b'{"error": "Not found"}')
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen", raises(error))
    result = boxdlist.fetch_movie_details("zzzxqwv", "")
    result["extra"] = 1   # changing the result must not change the constant
    assert boxdlist.NOT_FOUND == {"not_found": True}

def test_fetch_movie_details_wrong_address_is_not_marked(monkeypatch):
    # Vercel answers a wrong address with its own 404 page
    error = http_error(404, b"<html>The page could not be found</html>")
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen", raises(error))
    assert boxdlist.fetch_movie_details("Amelie", "2001") is None

def test_fetch_movie_details_404_without_body_returns_none(monkeypatch):
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen",
                        raises(http_error(404)))
    assert boxdlist.fetch_movie_details("Amelie", "2001") is None

@pytest.mark.parametrize("code", [400, 500, 502])
def test_fetch_movie_details_other_http_errors_are_not_marked(monkeypatch, code):
    # even with the same body, only a 404 means "not found"
    error = http_error(code, b'{"error": "Not found"}')
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen", raises(error))
    assert boxdlist.fetch_movie_details("Amelie", "2001") is None

@pytest.mark.parametrize("value, expected", [
    ({"not_found": True}, True),
    ({"not_found": False}, False),
    ({"not_found": 1}, False),        # only a real True counts
    ({"genres": ["Comedy"]}, False),
    ({}, False),
    (None, False),
    ("text", False),
])
def test_is_not_found(value, expected):
    assert boxdlist.is_not_found(value) is expected

def test_details_cache_keeps_the_not_found_marker(tmp_path, monkeypatch):
    cache_file(tmp_path, monkeypatch)
    original = {("Ghost", "2020"): dict(boxdlist.NOT_FOUND)}
    boxdlist.write_details_cache(original)
    assert boxdlist.read_details_cache() == original

def test_not_found_is_cached_and_not_marked_as_failed(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    key = boxdlist.movie_key(app.visible[0])
    app._on_details_result(app.visible[0], dict(boxdlist.NOT_FOUND))
    assert key in app.details_cache
    assert key not in app.details_failed
    assert panel_texts(app) == ("Amélie (2001)", "",
                                "No details found for this movie.")

def test_select_a_not_found_movie_skips_the_request(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.set_movies(movies)
    app.details_cache[boxdlist.movie_key(app.visible[0])] = dict(boxdlist.NOT_FOUND)
    select_row(app, "0")
    assert started == []   # no network needed
    assert panel_texts(app)[2] == "No details found for this movie."

def test_prefetch_skips_movies_known_to_be_not_found(app, movies):
    app.set_movies(movies)
    app.details_cache[boxdlist.movie_key(movies[0])] = dict(boxdlist.NOT_FOUND)
    app.prefetch_details()
    assert "Amélie" not in names(submitted_movies(app))
    assert len(app.executor.submitted) == 3

def test_build_summary_with_a_not_found_marker(movies):
    cache = {boxdlist.movie_key(movies[0]): dict(boxdlist.NOT_FOUND)}
    lines = boxdlist.build_summary(movies[:1], 1, True, 30, cache, set())
    assert lines[3] == ("", "meta")   # no genres or runtime, and no crash
    assert lines[4] == ("", "meta")   # and no rating either

# ---------- prefetch_details ----------
def submitted_movies(app):
    # the movie of every request that was sent to the executor
    return [args[0] for _, args in app.executor.submitted]

def test_prefetch_sends_one_request_per_movie(app, movies):
    app.set_movies(movies)
    app.prefetch_details()
    assert names(submitted_movies(app)) == names(movies)
    # every request goes to the background worker
    assert all(func == app._prefetch_worker for func, _ in app.executor.submitted)

def test_prefetch_skips_cached_movies(app, movies):
    app.set_movies(movies)
    app.details_cache[boxdlist.movie_key(movies[0])] = DETAILS_WITH_ID
    app.prefetch_details()
    assert "Amélie" not in names(submitted_movies(app))
    assert len(app.executor.submitted) == 3

def test_prefetch_skips_movies_already_on_their_way(app, movies):
    app.set_movies(movies)
    app.details_inflight.add(boxdlist.movie_key(movies[1]))
    app.prefetch_details()
    assert "Blade Runner" not in names(submitted_movies(app))

def test_prefetch_marks_every_movie_as_on_its_way(app, movies):
    app.set_movies(movies)
    app.prefetch_details()
    assert app.details_inflight == {boxdlist.movie_key(m) for m in movies}

def test_prefetch_sets_the_counters(app, movies):
    app.set_movies(movies)
    app.prefetch_done = 5   # a leftover from an older round
    app.prefetch_details()
    assert app.prefetch_total == 4
    assert app.prefetch_done == 0

def test_prefetch_with_everything_cached_sends_nothing(app, movies):
    app.set_movies(movies)
    for m in movies:
        app.details_cache[boxdlist.movie_key(m)] = DETAILS_WITH_ID
    app.prefetch_details()
    assert app.executor.submitted == []
    assert app.details_inflight == set()

def test_prefetch_asks_once_for_duplicate_movies(app):
    app.set_movies([movie("Same"), movie("Same")])
    app.prefetch_details()
    assert len(app.executor.submitted) == 1

def test_prefetch_twice_does_not_repeat_requests(app, movies):
    app.set_movies(movies)
    app.prefetch_details()
    app.prefetch_details()   # everything is already on its way
    assert len(app.executor.submitted) == 4

# ---------- _prefetch_worker ----------
def test_prefetch_worker_hands_the_result_to_the_main_thread(app, movies, monkeypatch):
    monkeypatch.setattr(boxdlist, "fetch_movie_details",
                        lambda name, year: DETAILS)
    scheduled = []
    # capture after() instead of waiting for Tk to run it
    monkeypatch.setattr(app, "after",
                        lambda ms, func, *args: scheduled.append((ms, func, args)))
    app._prefetch_worker(movies[0])
    assert scheduled == [(0, app._on_prefetch_result, (movies[0], DETAILS))]

def test_prefetch_worker_passes_failures_on(app, movies, monkeypatch):
    # the fixture already makes fetch_movie_details return None
    scheduled = []
    monkeypatch.setattr(app, "after",
                        lambda ms, func, *args: scheduled.append(args))
    app._prefetch_worker(movies[0])
    assert scheduled == [(movies[0], None)]

@pytest.mark.parametrize("error", [RuntimeError, tk.TclError])
def test_prefetch_worker_ignores_a_closed_window(app, movies, monkeypatch, error):
    def window_is_gone(*args, **kwargs):
        raise error("window closed")
    monkeypatch.setattr(app, "after", window_is_gone)
    app._prefetch_worker(movies[0])   # must not raise

# ---------- _on_prefetch_result ----------
def test_prefetch_result_stores_the_details(app, movies):
    app.prefetch_total = 2
    app._on_prefetch_result(movies[0], DETAILS)
    assert app.details_cache[boxdlist.movie_key(movies[0])] == DETAILS

def test_prefetch_result_takes_the_movie_off_the_waiting_list(app, movies):
    key = boxdlist.movie_key(movies[0])
    app.details_inflight.add(key)
    app.prefetch_total = 2
    app._on_prefetch_result(movies[0], DETAILS)
    assert key not in app.details_inflight

def test_prefetch_result_shows_the_progress(app, movies):
    app.prefetch_total = 3
    app.prefetch_done = 0
    app._on_prefetch_result(movies[0], DETAILS)
    assert app.prefetch_done == 1
    assert app.status.cget("text") == "Details 1/3"

def test_prefetch_last_result_shows_ready(app, movies):
    app.prefetch_total = 2
    app.prefetch_done = 0
    app._on_prefetch_result(movies[0], DETAILS)
    app._on_prefetch_result(movies[1], DETAILS)
    assert app.status.cget("text") == "Details ready"

def test_prefetch_failed_result_still_counts(app, movies):
    app.prefetch_total = 2
    app.prefetch_done = 0
    app._on_prefetch_result(movies[0], None)
    assert app.prefetch_done == 1
    assert app.status.cget("text") == "Details 1/2"
    assert app.details_cache == {}   # a failure is not saved
    assert boxdlist.movie_key(movies[0]) in app.details_failed

def test_prefetch_result_past_the_total_still_shows_ready(app, movies):
    # a late answer from an older round can push the count over the total
    app.prefetch_total = 1
    app.prefetch_done = 1
    app._on_prefetch_result(movies[0], DETAILS)
    assert app.prefetch_done == 2
    assert app.status.cget("text") == "Details ready"

# ---------- prefetch is started by the imports ----------
def test_load_path_starts_the_prefetch(app, movies, tmp_path, monkeypatch):
    quiet_import(monkeypatch)
    app.load_path(csv_file(tmp_path, movies))
    assert len(app.executor.submitted) == 4

def test_load_path_with_an_invalid_csv_starts_no_prefetch(app, tmp_path, monkeypatch):
    monkeypatch.setattr(boxdlist.messagebox, "showerror",
                        lambda *args, **kwargs: None)
    bad = tmp_path / "bad.csv"
    bad.write_text("Foo,Bar\n1,2\n", encoding="utf-8")   # wrong columns
    app.load_path(bad.as_posix())
    assert app.executor.submitted == []

def test_load_last_csv_starts_the_prefetch(app, movies, tmp_path, monkeypatch):
    path = csv_file(tmp_path, movies)
    monkeypatch.setattr(boxdlist, "read_last_path", lambda: path)
    app.load_last_csv()
    assert len(app.executor.submitted) == 4

def test_load_last_csv_without_a_file_starts_no_prefetch(app, tmp_path, monkeypatch):
    monkeypatch.setattr(boxdlist, "read_last_path",
                        lambda: str(tmp_path / "missing.csv"))
    app.load_last_csv()
    assert app.executor.submitted == []
    
def test_load_last_csv_missing_file_shows_a_message(app, tmp_path, monkeypatch):
    monkeypatch.setattr(boxdlist, "read_last_path",
                        lambda: str(tmp_path / "missing.csv"))
    app.load_last_csv()
    assert app.status.cget("text") == "Last CSV not found"

def test_load_last_csv_missing_file_message_does_not_clear_itself(app, tmp_path, monkeypatch):
    monkeypatch.setattr(boxdlist, "read_last_path",
                        lambda: str(tmp_path / "missing.csv"))
    app.load_last_csv()
    # keep=True means no timer was started
    assert app._status_job is None

def test_load_last_csv_without_a_saved_path_shows_no_message(app, monkeypatch):
    # first run: nothing was saved, so there is nothing to complain about
    monkeypatch.setattr(boxdlist, "read_last_path", lambda: None)
    app.load_last_csv()
    assert app.status.cget("text") == ""

def test_load_last_csv_with_a_good_file_shows_no_message(app, movies, tmp_path, monkeypatch):
    path = csv_file(tmp_path, movies)
    monkeypatch.setattr(boxdlist, "read_last_path", lambda: path)
    app.load_last_csv()
    assert app.status.cget("text") == ""

# ---------- closing the app ----------
def test_on_close_drops_the_queued_requests(app, monkeypatch):
    monkeypatch.setattr(boxdlist, "read_config", lambda: {})
    monkeypatch.setattr(boxdlist, "write_config", lambda data: None)
    monkeypatch.setattr(app, "destroy", lambda: None)
    app.on_close()
    assert app.executor.shutdown_calls == [{"wait": False, "cancel_futures": True}]
    
# ---------- read_ratings ----------
def write_ratings(path, lines):
    # Writes a tiny IMDb ratings file, with the header line first
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write("tconst\taverageRating\tnumVotes\n")
        f.write("\n".join(lines) + "\n")
    return path

def test_read_ratings_keeps_only_wanted_ids(tmp_path):
    path = write_ratings(tmp_path / "r.tsv.gz", [
        "tt0000001\t8.3\t790000",
        "tt0000002\t6.1\t1200",
        "tt0000003\t7.0\t50",
    ])
    result = boxdlist.read_ratings(path, {"tt0000001", "tt0000003"})
    assert result == {"tt0000001": (8.3, 790000), "tt0000003": (7.0, 50)}

def test_read_ratings_ignores_the_header(tmp_path):
    path = write_ratings(tmp_path / "r.tsv.gz", ["tt0000001\t8.3\t790000"])
    # "tconst" is the header text, so it must never show up as a result
    assert boxdlist.read_ratings(path, {"tconst"}) == {}

def test_read_ratings_skips_a_line_with_a_bad_number(tmp_path):
    path = write_ratings(tmp_path / "r.tsv.gz", [
        "tt0000001\tabc\t10",         # rating is not a number
        "tt0000002\t6.1\t1200",
    ])
    result = boxdlist.read_ratings(path, {"tt0000001", "tt0000002"})
    assert result == {"tt0000002": (6.1, 1200)}   # the good line still works

def test_read_ratings_skips_a_line_with_missing_columns(tmp_path):
    path = write_ratings(tmp_path / "r.tsv.gz", [
        "tt0000001\t8.3",             # votes column is missing
        "tt0000002\t6.1\t1200",
    ])
    result = boxdlist.read_ratings(path, {"tt0000001", "tt0000002"})
    assert result == {"tt0000002": (6.1, 1200)}

def test_read_ratings_with_nothing_wanted_returns_empty(tmp_path):
    path = write_ratings(tmp_path / "r.tsv.gz", ["tt0000001\t8.3\t790000"])
    assert boxdlist.read_ratings(path, set()) == {}

def test_read_ratings_missing_file_raises_oserror(tmp_path):
    # the caller decides what to do, like with the other network and file helpers
    with pytest.raises(OSError):
        boxdlist.read_ratings(tmp_path / "missing.tsv.gz", {"tt0000001"})
        
# ---------- download_ratings and read_downloaded_ratings ----------
GOOD_GZ = gzip.compress(
    b"tconst\taverageRating\tnumVotes\ntt0000001\t8.3\t790000\n")

def fake_download(monkeypatch, tmp_path, content=None, ok=True):
    # Points the temp folder to tmp_path and fakes the download.
    # 'content' is what gets written to the file, 'ok' is what download_file returns.
    monkeypatch.setattr(boxdlist.tempfile, "gettempdir", lambda: str(tmp_path))
    def fake(url, target):
        if content is not None:
            target.write_bytes(content)
        return ok
    monkeypatch.setattr(boxdlist, "download_file", fake)
    return tmp_path / "boxdlist_ratings.tsv.gz"

def test_download_ratings_returns_the_path_of_the_file(tmp_path, monkeypatch):
    target = fake_download(monkeypatch, tmp_path, GOOD_GZ)
    assert boxdlist.download_ratings() == target
    assert target.exists()

def test_download_ratings_uses_the_imdb_address(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(boxdlist.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(boxdlist, "download_file",
                        lambda url, target: seen.append(url) or True)
    boxdlist.download_ratings()
    assert seen == [boxdlist.RATINGS_URL]

def test_download_ratings_failure_returns_none(tmp_path, monkeypatch):
    fake_download(monkeypatch, tmp_path, ok=False)
    assert boxdlist.download_ratings() is None

def test_download_ratings_failure_deletes_the_partial_file(tmp_path, monkeypatch):
    # the connection dropped halfway: a cut file stays behind and must be removed
    target = fake_download(monkeypatch, tmp_path, GOOD_GZ[:10], ok=False)
    boxdlist.download_ratings()
    assert not target.exists()

def downloaded_file(tmp_path, content):
    # a file like the one download_ratings leaves in the temp folder
    path = tmp_path / "boxdlist_ratings.tsv.gz"
    path.write_bytes(content)
    return path

def test_read_downloaded_ratings_returns_the_wanted_ratings(tmp_path):
    path = downloaded_file(tmp_path, GOOD_GZ)
    result = boxdlist.read_downloaded_ratings(path, {"tt0000001"})
    assert result == {"tt0000001": (8.3, 790000)}

def test_read_downloaded_ratings_deletes_the_big_file(tmp_path):
    path = downloaded_file(tmp_path, GOOD_GZ)
    boxdlist.read_downloaded_ratings(path, {"tt0000001"})
    assert not path.exists()

def test_read_downloaded_ratings_cut_file_returns_none_and_deletes_it(tmp_path):
    path = downloaded_file(tmp_path, GOOD_GZ[:-5])   # missing the end
    assert boxdlist.read_downloaded_ratings(path, {"tt0000001"}) is None
    assert not path.exists()

def test_read_downloaded_ratings_file_that_is_not_a_gz_returns_none(tmp_path):
    path = downloaded_file(tmp_path, b"this is not a gz file")
    assert boxdlist.read_downloaded_ratings(path, {"tt0000001"}) is None
    assert not path.exists()

def test_read_downloaded_ratings_missing_file_returns_none(tmp_path):
    assert boxdlist.read_downloaded_ratings(tmp_path / "missing.tsv.gz", {"tt1"}) is None
    
# ---------- ratings cache on disk ----------
def ratings_cache_file(tmp_path, monkeypatch, name="ratings.json"):
    # points the ratings cache to a temp file, so the real one is never touched
    path = tmp_path / name
    monkeypatch.setattr(boxdlist, "RATINGS_CACHE_FILE", path)
    return path

def test_ratings_cache_save_and_read(tmp_path, monkeypatch):
    ratings_cache_file(tmp_path, monkeypatch)
    original = {"tt0000001": (8.3, 790000), "tt0000002": (6.1, 1200)}
    boxdlist.write_ratings_cache(original, date(2026, 11, 20))
    # tuples become lists in JSON, so they must come back as tuples
    assert boxdlist.read_ratings_cache() == (original, date(2026, 11, 20))

def test_ratings_cache_file_has_the_agreed_format(tmp_path, monkeypatch):
    path = ratings_cache_file(tmp_path, monkeypatch)
    boxdlist.write_ratings_cache({"tt0000001": (8.3, 790000)}, date(2026, 11, 20))
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data == {"updated": "2026-11-20", "ratings": {"tt0000001": [8.3, 790000]}}

def test_ratings_cache_missing_returns_empty(tmp_path, monkeypatch):
    ratings_cache_file(tmp_path, monkeypatch, "missing.json")
    assert boxdlist.read_ratings_cache() == ({}, None)

def test_ratings_cache_corrupted_returns_empty(tmp_path, monkeypatch):
    path = ratings_cache_file(tmp_path, monkeypatch)
    path.write_text("{this is not json", encoding="utf-8")
    assert boxdlist.read_ratings_cache() == ({}, None)

def test_ratings_cache_not_a_dict_returns_empty(tmp_path, monkeypatch):
    path = ratings_cache_file(tmp_path, monkeypatch)
    path.write_text('["not", "a", "dict"]', encoding="utf-8")
    assert boxdlist.read_ratings_cache() == ({}, None)

@pytest.mark.parametrize("updated", ['"banana"', "null", "5"])
def test_ratings_cache_invalid_date_keeps_the_ratings(tmp_path, monkeypatch, updated):
    path = ratings_cache_file(tmp_path, monkeypatch)
    path.write_text('{"updated": ' + updated + ', "ratings": {"tt1": [8.3, 10]}}',
                    encoding="utf-8")
    # a bad date must not throw away good ratings
    assert boxdlist.read_ratings_cache() == ({"tt1": (8.3, 10)}, None)

def test_ratings_cache_without_date_keeps_the_ratings(tmp_path, monkeypatch):
    path = ratings_cache_file(tmp_path, monkeypatch)
    path.write_text('{"ratings": {"tt1": [8.3, 10]}}', encoding="utf-8")
    assert boxdlist.read_ratings_cache() == ({"tt1": (8.3, 10)}, None)

def test_ratings_cache_ratings_not_a_dict_keeps_the_date(tmp_path, monkeypatch):
    path = ratings_cache_file(tmp_path, monkeypatch)
    path.write_text('{"updated": "2026-11-20", "ratings": [1, 2]}', encoding="utf-8")
    assert boxdlist.read_ratings_cache() == ({}, date(2026, 11, 20))

def test_ratings_cache_skips_invalid_entries(tmp_path, monkeypatch):
    path = ratings_cache_file(tmp_path, monkeypatch)
    path.write_text(
        '{"updated": "2026-11-20", "ratings": {'
        '"text": "8.3", '          # not a list
        '"short": [8.3], '         # only one value
        '"long": [8.3, 10, 5], '   # three values
        '"bool_rating": [true, 5], '
        '"bool_votes": [8.3, true], '
        '"text_rating": ["8.3", 10], '
        '"float_votes": [8.3, 10.5], '
        '"ok": [7, 50]}}',         # an int rating is fine
        encoding="utf-8")
    assert boxdlist.read_ratings_cache() == ({"ok": (7.0, 50)}, date(2026, 11, 20))

def test_ratings_cache_save_in_missing_folder_creates_it(tmp_path, monkeypatch):
    path = tmp_path / "missing_folder" / "ratings.json"
    monkeypatch.setattr(boxdlist, "RATINGS_CACHE_FILE", path)
    boxdlist.write_ratings_cache({"tt1": (8.3, 10)}, date(2026, 11, 20))   # must not raise
    assert path.exists()

def test_ratings_cache_save_error_does_not_crash(tmp_path, monkeypatch):
    # the "file" is really a folder, so writing to it fails with an OSError
    folder = tmp_path / "ratings.json"
    folder.mkdir()
    monkeypatch.setattr(boxdlist, "RATINGS_CACHE_FILE", folder)
    boxdlist.write_ratings_cache({"tt1": (8.3, 10)}, date(2026, 11, 20))   # must be silent
    
# ---------- wanted_imdb_ids ----------
def test_wanted_imdb_ids_takes_the_ids_from_the_cache(movies):
    cache = {boxdlist.movie_key(movies[0]): {"imdb_id": "tt0000001"},
             boxdlist.movie_key(movies[1]): {"imdb_id": "tt0000002"}}
    assert boxdlist.wanted_imdb_ids(movies, cache) == {"tt0000001", "tt0000002"}

def test_wanted_imdb_ids_ignores_movies_without_details(movies):
    cache = {boxdlist.movie_key(movies[0]): {"imdb_id": "tt0000001"}}
    assert boxdlist.wanted_imdb_ids(movies, cache) == {"tt0000001"}

def test_wanted_imdb_ids_ignores_the_not_found_marker(movies):
    cache = {boxdlist.movie_key(movies[0]): dict(boxdlist.NOT_FOUND)}
    assert boxdlist.wanted_imdb_ids(movies, cache) == set()

@pytest.mark.parametrize("imdb_id", [None, "", 123, ["tt1"]])
def test_wanted_imdb_ids_ignores_invalid_ids(movies, imdb_id):
    # the proxy sends null when TMDB has no id
    cache = {boxdlist.movie_key(movies[0]): {"imdb_id": imdb_id}}
    assert boxdlist.wanted_imdb_ids(movies, cache) == set()

def test_wanted_imdb_ids_ignores_details_without_the_key(movies):
    # details saved before the proxy sent imdb_id
    cache = {boxdlist.movie_key(movies[0]): {"genres": ["Comedy"]}}
    assert boxdlist.wanted_imdb_ids(movies, cache) == set()

def test_wanted_imdb_ids_ignores_movies_that_are_not_in_the_list(movies):
    # a deleted movie can still be in the cache
    cache = {("Deleted", "1999"): {"imdb_id": "tt0000009"}}
    assert boxdlist.wanted_imdb_ids(movies, cache) == set()

def test_wanted_imdb_ids_duplicates_give_one_id():
    items = [movie("Same"), movie("Same")]
    cache = {boxdlist.movie_key(items[0]): {"imdb_id": "tt0000001"}}
    assert boxdlist.wanted_imdb_ids(items, cache) == {"tt0000001"}

def test_wanted_imdb_ids_with_no_movies():
    assert boxdlist.wanted_imdb_ids([], {}) == set()
    
# ---------- ratings_need_update ----------
TODAY_RATINGS = date(2026, 11, 20)

def test_ratings_need_update_when_there_is_no_date():
    assert boxdlist.ratings_need_update(None, TODAY_RATINGS) is True

def test_ratings_do_not_need_update_when_saved_today():
    assert boxdlist.ratings_need_update(TODAY_RATINGS, TODAY_RATINGS) is False

def test_ratings_do_not_need_update_when_recent():
    assert boxdlist.ratings_need_update(date(2026, 11, 19), TODAY_RATINGS) is False

def test_ratings_do_not_need_update_one_day_before_the_limit():
    # 6 days old, the limit is 5
    assert boxdlist.ratings_need_update(date(2026, 11, 14), TODAY_RATINGS) is True

def test_ratings_need_update_exactly_at_the_limit():
    # 7 days old counts as too old
    assert boxdlist.ratings_need_update(date(2026, 11, 13), TODAY_RATINGS) is True

def test_ratings_need_update_when_very_old():
    assert boxdlist.ratings_need_update(date(2025, 1, 1), TODAY_RATINGS) is True

def test_ratings_need_update_when_the_date_is_in_the_future():
    # the PC clock may have been changed
    assert boxdlist.ratings_need_update(date(2026, 12, 1), TODAY_RATINGS) is True
    
# ---------- ratings state ----------
def test_app_starts_with_no_ratings(app):
    assert app.ratings == {}
    assert app.ratings_updated is None
    assert app.ratings_file is None
    assert app.ratings_downloading is False
    assert app.ratings_loading is False
    
# ---------- ratings download ----------
def test_read_ratings_worker_hands_the_result_to_the_main_thread(app, monkeypatch):
    asked = []
    def fake_read(path, wanted):
        asked.append((path, wanted))
        return {"tt1": (8.3, 10)}
    monkeypatch.setattr(boxdlist, "read_downloaded_ratings", fake_read)
    scheduled = []
    # capture after() instead of waiting for Tk to run it
    monkeypatch.setattr(app, "after",
                        lambda ms, func, *args: scheduled.append((ms, func, args)))
    app._read_ratings_worker({"tt1"}, Path("r.tsv.gz"))
    assert asked == [(Path("r.tsv.gz"), {"tt1"})]
    assert scheduled == [(0, app._on_ratings_result, ({"tt1": (8.3, 10)},))]

def test_read_ratings_worker_passes_failures_on(app, monkeypatch):
    # the fixture already makes read_downloaded_ratings return None
    scheduled = []
    monkeypatch.setattr(app, "after",
                        lambda ms, func, *args: scheduled.append(args))
    app._read_ratings_worker({"tt1"}, Path("r.tsv.gz"))
    assert scheduled == [(None,)]

@pytest.mark.parametrize("error", [RuntimeError, tk.TclError])
def test_read_ratings_worker_ignores_a_closed_window(app, monkeypatch, error):
    def window_is_gone(*args, **kwargs):
        raise error("window closed")
    monkeypatch.setattr(app, "after", window_is_gone)
    app._read_ratings_worker({"tt1"}, Path("r.tsv.gz"))   # must not raise

def test_download_ratings_worker_hands_the_path_to_the_main_thread(app, monkeypatch):
    path = Path("r.tsv.gz")
    monkeypatch.setattr(boxdlist, "download_ratings", lambda: path)
    scheduled = []
    monkeypatch.setattr(app, "after",
                        lambda ms, func, *args: scheduled.append((ms, func, args)))
    app._download_ratings_worker()
    assert scheduled == [(0, app._on_ratings_downloaded, (path,))]

def test_download_ratings_worker_passes_failures_on(app, monkeypatch):
    # the fixture already makes download_ratings return None
    scheduled = []
    monkeypatch.setattr(app, "after",
                        lambda ms, func, *args: scheduled.append(args))
    app._download_ratings_worker()
    assert scheduled == [(None,)]

@pytest.mark.parametrize("error", [RuntimeError, tk.TclError])
def test_download_ratings_worker_closed_window_deletes_the_file(app, tmp_path, monkeypatch, error):
    path = tmp_path / "r.tsv.gz"
    path.write_bytes(GOOD_GZ)
    monkeypatch.setattr(boxdlist, "download_ratings", lambda: path)
    def window_is_gone(*args, **kwargs):
        raise error("window closed")
    monkeypatch.setattr(app, "after", window_is_gone)
    app._download_ratings_worker()   # must not raise
    assert not path.exists()   # nobody will read it, so it must not stay behind

def test_ratings_result_shows_a_message(app):
    app._on_ratings_result({"tt1": (8.3, 10)})
    assert app.status.cget("text") == "Ratings ready"

def test_ratings_result_failure_shows_a_message(app):
    app._on_ratings_result(None)
    assert app.status.cget("text") == "Could not load ratings"

def capture_ratings_writes(monkeypatch):
    # Fake write_ratings_cache that only records what it was asked to save
    saved = []
    monkeypatch.setattr(boxdlist, "write_ratings_cache",
                        lambda ratings, today: saved.append((dict(ratings), today)))
    return saved

def test_ratings_result_stores_and_saves_the_ratings(app, monkeypatch):
    saved = capture_ratings_writes(monkeypatch)
    app.ratings_loading = True
    app._on_ratings_result({"tt1": (8.3, 10)})
    assert app.ratings == {"tt1": (8.3, 10)}
    assert app.ratings_updated == date.today()
    assert saved == [({"tt1": (8.3, 10)}, date.today())]
    assert app.ratings_loading is False

def test_ratings_result_failure_keeps_the_old_ratings(app, monkeypatch):
    saved = capture_ratings_writes(monkeypatch)
    app.ratings = {"tt1": (8.3, 10)}
    app.ratings_updated = date(2026, 11, 1)
    app.ratings_loading = True
    app._on_ratings_result(None)
    assert app.ratings == {"tt1": (8.3, 10)}
    assert app.ratings_updated == date(2026, 11, 1)   # so the next start tries again
    assert saved == []
    assert app.ratings_loading is False

def test_ratings_result_empty_dict_counts_as_success(app, monkeypatch):
    # the file was read fine, none of our ids were in it
    saved = capture_ratings_writes(monkeypatch)
    app.ratings_loading = True
    app._on_ratings_result({})
    assert app.ratings == {}
    assert app.ratings_updated == date.today()
    assert saved == [({}, date.today())]
    assert app.ratings_loading is False
    
# ---------- update_ratings ----------
def ratings_ready_app(app, movies):
    # a list with one movie whose imdb id is already in the details cache
    app.set_movies(movies)
    app.details_cache[boxdlist.movie_key(movies[0])] = {
    "imdb_id": "tt0000001", "poster_path": None}

def test_update_ratings_starts_the_download_when_there_are_no_saved_ratings(
        app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    ratings_ready_app(app, movies)
    app.update_ratings()
    assert len(started) == 1
    assert started[0].target == app._download_ratings_worker
    assert app.ratings_downloading is True
    assert app.ratings_loading is False   # nothing to read yet
    assert app.status.cget("text") == "Downloading ratings..."

def test_update_ratings_starts_the_download_when_the_ratings_are_old(
        app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    ratings_ready_app(app, movies)
    app.ratings_updated = date.today() - timedelta(days=30)
    app.update_ratings()
    assert len(started) == 1
    assert started[0].target == app._download_ratings_worker

def test_update_ratings_reads_a_file_that_is_already_downloaded(
        app, movies, monkeypatch, tmp_path):
    started = fake_threads(monkeypatch)
    ratings_ready_app(app, movies)
    path = tmp_path / "r.tsv.gz"
    app.ratings_file = path
    app.update_ratings()
    assert len(started) == 1
    assert started[0].target == app._read_ratings_worker
    assert started[0].args == ({"tt0000001"}, path)
    assert app.ratings_file is None   # the worker has it now
    assert app.ratings_loading is True

def test_update_ratings_waits_while_the_download_is_running(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    ratings_ready_app(app, movies)
    app.ratings_downloading = True   # the early download is still running
    app.update_ratings()
    assert started == []   # no second download, and nothing to read yet
    assert app.status.cget("text") == "Downloading ratings..."

def test_update_ratings_skips_fresh_ratings(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    ratings_ready_app(app, movies)
    app.ratings_updated = date.today()
    app.ratings = {"tt0000001": (8.2, 100)}   # this film was already looked up
    app.update_ratings()
    assert started == []
    assert app.ratings_downloading is False
    assert app.ratings_loading is False

def test_update_ratings_with_fresh_ratings_deletes_a_leftover_file(app, movies, tmp_path):
    ratings_ready_app(app, movies)
    app.ratings_updated = date.today()
    app.ratings = {"tt0000001": (8.2, 100)}   # this film was already looked up
    leftover = tmp_path / "r.tsv.gz"
    leftover.write_bytes(GOOD_GZ)
    app.ratings_file = leftover
    app.update_ratings()
    assert not leftover.exists()
    assert app.ratings_file is None

def test_update_ratings_with_no_ids_downloads_nothing(app, movies, monkeypatch):
    # movies with no details yet have no imdb id, so there is nothing to look up
    started = fake_threads(monkeypatch)
    app.set_movies(movies)
    app.update_ratings()
    assert started == []
    assert app.ratings_downloading is False

def test_update_ratings_with_no_ids_deletes_the_downloaded_file(app, movies, tmp_path):
    app.set_movies(movies)
    leftover = tmp_path / "r.tsv.gz"
    leftover.write_bytes(GOOD_GZ)
    app.ratings_file = leftover
    app.update_ratings()
    assert not leftover.exists()
    assert app.ratings_file is None

def test_update_ratings_with_no_movies_downloads_nothing(app, monkeypatch):
    started = fake_threads(monkeypatch)
    app.update_ratings()
    assert started == []

def test_update_ratings_does_not_start_two_downloads(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    ratings_ready_app(app, movies)
    app.update_ratings()
    app.update_ratings()   # the first download is still running
    assert len(started) == 1

def test_update_ratings_does_not_read_twice(app, movies, monkeypatch, tmp_path):
    started = fake_threads(monkeypatch)
    ratings_ready_app(app, movies)
    path = tmp_path / "r.tsv.gz"
    app.ratings_file = path
    app.ratings_loading = True   # a read is already running
    app.update_ratings()
    assert started == []
    assert app.ratings_file == path   # kept for later

# ---------- start_ratings_download ----------
def test_start_ratings_download_starts_only_one_download(app, monkeypatch):
    started = fake_threads(monkeypatch)
    app.start_ratings_download()
    app.start_ratings_download()   # already on its way
    assert len(started) == 1
    assert started[0].target == app._download_ratings_worker
    assert app.ratings_downloading is True

def test_start_ratings_download_skips_fresh_ratings(app, monkeypatch):
    started = fake_threads(monkeypatch)
    app.ratings_updated = date.today()
    app.start_ratings_download()
    assert started == []
    assert app.ratings_downloading is False

def test_start_ratings_download_skips_when_the_file_is_already_here(
        app, monkeypatch, tmp_path):
    started = fake_threads(monkeypatch)
    app.ratings_file = tmp_path / "r.tsv.gz"
    app.start_ratings_download()
    assert started == []

def test_start_ratings_download_shows_no_message(app, monkeypatch):
    # while the details come in, the corner shows their progress instead
    fake_threads(monkeypatch)
    app.start_ratings_download()
    assert app.status.cget("text") == ""

# ---------- _on_ratings_downloaded ----------
def test_downloaded_file_waits_until_the_details_are_ready(
        app, movies, monkeypatch, tmp_path):
    started = fake_threads(monkeypatch)
    ratings_ready_app(app, movies)
    app.prefetch_total = 5   # the details are still arriving
    app.prefetch_done = 2
    app.ratings_downloading = True
    path = tmp_path / "r.tsv.gz"
    app._on_ratings_downloaded(path)
    assert app.ratings_downloading is False
    assert app.ratings_file == path
    assert started == []   # reading now would miss films that have no id yet

def test_downloaded_file_is_read_when_the_details_are_already_ready(
        app, movies, monkeypatch, tmp_path):
    started = fake_threads(monkeypatch)
    ratings_ready_app(app, movies)
    app.prefetch_total = 5
    app.prefetch_done = 5
    app.ratings_downloading = True
    path = tmp_path / "r.tsv.gz"
    app._on_ratings_downloaded(path)
    assert len(started) == 1
    assert started[0].target == app._read_ratings_worker
    assert started[0].args == ({"tt0000001"}, path)
    assert app.ratings_file is None
    assert app.ratings_loading is True

def test_failed_download_shows_a_message_and_reads_nothing(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    ratings_ready_app(app, movies)
    app.ratings_downloading = True
    app._on_ratings_downloaded(None)
    assert app.ratings_downloading is False
    assert app.ratings_file is None
    assert started == []
    assert app.status.cget("text") == "Could not download ratings"

# ---------- ratings start with the details ----------
def test_prefetch_with_everything_cached_starts_the_ratings_download(
        app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    ratings_ready_app(app, movies)
    for m in movies[1:]:
        app.details_cache[boxdlist.movie_key(m)] = DETAILS_WITH_ID
    app.prefetch_details()
    assert app.executor.submitted == []   # no details to fetch
    assert len(started) == 1
    assert started[0].target == app._download_ratings_worker

def test_prefetch_with_pending_details_starts_the_download_at_once(
        app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.set_movies(movies)
    app.prefetch_details()
    assert len(app.executor.submitted) == 4
    assert len(started) == 1   # the file downloads while the details come in
    assert started[0].target == app._download_ratings_worker

def test_prefetch_with_pending_details_and_fresh_ratings_downloads_nothing(
        app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.set_movies(movies)
    app.ratings_updated = date.today()
    app.prefetch_details()
    assert started == []

def test_last_prefetch_result_reads_the_downloaded_file(
        app, movies, monkeypatch, tmp_path):
    started = fake_threads(monkeypatch)
    app.set_movies(movies)
    path = tmp_path / "r.tsv.gz"
    app.ratings_file = path   # the early download already finished
    app.prefetch_total = 1
    app.prefetch_done = 0
    app._on_prefetch_result(movies[0], {"imdb_id": "tt0000001"})
    assert len(started) == 1
    assert started[0].target == app._read_ratings_worker
    assert started[0].args == ({"tt0000001"}, path)

def test_last_prefetch_result_waits_for_a_download_that_is_still_running(
        app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.set_movies(movies)
    app.ratings_downloading = True
    app.prefetch_total = 1
    app.prefetch_done = 0
    app._on_prefetch_result(movies[0], {"imdb_id": "tt0000001"})
    assert started == []   # _on_ratings_downloaded will read it later
    assert app.status.cget("text") == "Downloading ratings..."

def test_last_prefetch_result_starts_a_download_if_there_is_none(
        app, movies, monkeypatch):
    # for example, the early download failed
    started = fake_threads(monkeypatch)
    app.set_movies(movies)
    app.prefetch_total = 1
    app.prefetch_done = 0
    app._on_prefetch_result(movies[0], {"imdb_id": "tt0000001"})
    assert len(started) == 1
    assert started[0].target == app._download_ratings_worker

def test_prefetch_result_in_the_middle_does_not_touch_the_ratings(
        app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.set_movies(movies)
    app.prefetch_total = 2
    app.prefetch_done = 0
    app._on_prefetch_result(movies[0], {"imdb_id": "tt0000001"})
    assert started == []   # one more answer is still missing

def test_on_close_deletes_a_downloaded_ratings_file(app, monkeypatch, tmp_path):
    monkeypatch.setattr(boxdlist, "read_config", lambda: {})
    monkeypatch.setattr(boxdlist, "write_config", lambda data: None)
    monkeypatch.setattr(app, "destroy", lambda: None)
    leftover = tmp_path / "r.tsv.gz"
    leftover.write_bytes(GOOD_GZ)
    app.ratings_file = leftover
    app.on_close()
    assert not leftover.exists()
    assert app.ratings_file is None
    
# ---------- details_outdated ----------
@pytest.mark.parametrize("details, expected", [
    ({"genres": ["Comedy"]}, True),                          # saved before imdb_id existed
    ({}, True),
    ({"imdb_id": "tt0000001"}, True),                        # has the id, but no poster_path yet
    ({"imdb_id": "tt0000001", "poster_path": "/a.jpg"}, False),   # up to date
    ({"imdb_id": None, "poster_path": None}, False),         # TMDB has neither: do not ask again
    (dict(boxdlist.NOT_FOUND), False),
])
def test_details_outdated(details, expected):
    assert boxdlist.details_outdated(details) is expected

def test_movies_to_fetch_asks_again_for_outdated_details(movies):
    cache = {boxdlist.movie_key(movies[0]): {"runtime": 90}}   # no imdb_id
    result = boxdlist.movies_to_fetch(movies, cache, set())
    assert names(result) == names(movies)

def test_movies_to_fetch_skips_up_to_date_details(movies):
    cache = {boxdlist.movie_key(movies[0]): {"imdb_id": None, "poster_path": None}} # null counts as up to date
    result = boxdlist.movies_to_fetch(movies, cache, set())
    assert "Amélie" not in names(result)

def test_movies_to_fetch_skips_the_not_found_marker(movies):
    cache = {boxdlist.movie_key(movies[0]): dict(boxdlist.NOT_FOUND)}
    result = boxdlist.movies_to_fetch(movies, cache, set())
    assert "Amélie" not in names(result)

def test_movies_to_fetch_outdated_details_still_respect_the_waiting_list(movies):
    key = boxdlist.movie_key(movies[0])
    result = boxdlist.movies_to_fetch(movies, {key: {"runtime": 90}}, {key})
    assert "Amélie" not in names(result)   # already on its way

def test_prefetch_asks_again_for_outdated_details(app, movies):
    app.set_movies(movies)
    app.details_cache[boxdlist.movie_key(movies[0])] = DETAILS   # no imdb_id
    app.prefetch_details()
    assert "Amélie" in names(submitted_movies(app))

def test_outdated_details_are_replaced_by_the_new_answer(app, movies):
    key = boxdlist.movie_key(movies[0])
    app.details_cache[key] = {"runtime": 90}
    app.prefetch_total = 2
    app.prefetch_done = 0
    app._on_prefetch_result(movies[0], DETAILS_WITH_ID)
    assert app.details_cache[key] == DETAILS_WITH_ID

def test_failed_request_keeps_the_old_details(app, movies):
    # the old entry stays, so the next start tries again
    key = boxdlist.movie_key(movies[0])
    app.details_cache[key] = DETAILS
    app.prefetch_total = 2
    app.prefetch_done = 0
    app._on_prefetch_result(movies[0], None)
    assert app.details_cache[key] == DETAILS
    
# ---------- format_rating ----------
@pytest.mark.parametrize("rating, votes, expected", [
    (8.2, 850628, "★ 8.2/10 (850k votes)"),
    (7.5, 1200000, "★ 7.5/10 (1.2M votes)"),
    (6.0, 950, "★ 6.0/10 (950 votes)"),      # one decimal, so 6.0 and not 6
    (7, 50, "★ 7.0/10 (50 votes)"),          # a whole number rating is fine
    (10, 100, "★ 10.0/10 (100 votes)"),      # the highest valid rating
    (8.3, 0, "★ 8.3/10 (0 votes)"),
    (8.3, 999, "★ 8.3/10 (999 votes)"),      # just below the thousands limit
    (8.3, 1000, "★ 8.3/10 (1k votes)"),      # exactly at the limit
    (8.3, 999999, "★ 8.3/10 (999k votes)"),  # just below the millions limit
    (8.3, 1000000, "★ 8.3/10 (1.0M votes)"), # exactly at the limit
])
def test_format_rating(rating, votes, expected):
    assert boxdlist.format_rating(rating, votes) == expected

@pytest.mark.parametrize("rating, votes", [
    (0, 100),        # no rating yet
    (-1, 100),       # negative makes no sense
    (10.5, 100),     # above the scale
    (None, 100),     # missing
    ("8.2", 100),    # text is not trusted
    (True, 100),     # True counts as 1 in Python, but it is not a rating
    (8.2, None),     # missing votes
    (8.2, "100"),    # text is not trusted
    (8.2, 10.5),     # a float is not a whole number of votes
    (8.2, True),     # True is not a number of votes
    (8.2, -1),       # negative makes no sense
])
def test_format_rating_invalid_values_give_empty_text(rating, votes):
    assert boxdlist.format_rating(rating, votes) == ""
        
# ---------- the panel refreshes when the ratings arrive ----------
WITH_ID = {"genres": ["Comedy"], "runtime": 122, "imdb_id": "tt0000001"}

def cached_with_id(app, movie_item):
    # puts up to date details (with an imdb id) in the cache
    app.details_cache[boxdlist.movie_key(movie_item)] = {**WITH_ID, "overview": "A story."}

def test_ratings_arriving_refresh_the_open_panel(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    cached_with_id(app, app.visible[0])
    select_row(app, "0")
    assert panel_texts(app) == ("Amélie (2001)", "Comedy · 2h 02min", "A story.")
    assert app.details_rating.cget("text") == ""   # no rating yet
    app._on_ratings_result({"tt0000001": (8.2, 850628)})
    assert panel_texts(app) == ("Amélie (2001)", "Comedy · 2h 02min", "A story.")
    assert app.details_rating.cget("text") == "★ 8.2/10 (850k votes)"

def test_ratings_arriving_do_not_replace_the_skeleton(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")   # no details in the cache, so the skeleton shows
    app._on_ratings_result({"tt0000001": (8.2, 850628)})
    assert panel_texts(app) == ("Amélie (2001)", "", "")
    assert app.skeleton.winfo_manager() == "pack"

def test_ratings_arriving_do_not_replace_the_error_message(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    app._on_details_result(app.visible[0], None)   # the request failed
    app._on_ratings_result({"tt0000001": (8.2, 850628)})
    assert panel_texts(app) == ("Amélie (2001)", "", "Could not load details.")

def test_ratings_arriving_with_nothing_selected_keep_the_panel_empty(app, movies):
    app.set_movies(movies)
    cached_with_id(app, app.visible[0])
    app._on_ratings_result({"tt0000001": (8.2, 850628)})
    assert panel_texts(app) == ("", "", "")

def test_failed_ratings_do_not_touch_the_panel(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    cached_with_id(app, app.visible[0])
    select_row(app, "0")
    app._on_ratings_result(None)
    assert app.details_meta.cget("text") == "Comedy · 2h 02min"

def test_ratings_arriving_with_several_movies_selected_do_not_crash(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    set_space(app, monkeypatch)
    app.set_movies(movies)
    select_two(app)
    app._on_ratings_result({"tt0000001": (8.2, 850628)})
    assert app.details_target is None
    assert panel_texts(app) == ("", "", "")   # the one movie view stays empty
    
# ---------- ratings in the list of several movies ----------
def test_list_shows_the_ratings(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    set_space(app, monkeypatch, lines=40, width=60)
    app.set_movies(movies)
    cached_with_id(app, app.visible[0])
    app.ratings = {"tt0000001": (8.2, 850628)}
    select_two(app)
    assert "★ 8.2/10 (850k votes)" in summary_text(app)

def test_ratings_arriving_refresh_the_list(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    set_space(app, monkeypatch, lines=40, width=60)
    app.set_movies(movies)
    cached_with_id(app, app.visible[0])
    select_two(app)
    assert "★" not in summary_text(app)   # no ratings yet
    app._on_ratings_result({"tt0000001": (8.2, 850628)})
    assert "★ 8.2/10 (850k votes)" in summary_text(app)

def test_failed_ratings_do_not_touch_the_list(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    set_space(app, monkeypatch, lines=40, width=60)
    app.set_movies(movies)
    cached_with_id(app, app.visible[0])
    select_two(app)
    before = summary_text(app)
    app._on_ratings_result(None)
    assert summary_text(app) == before
    
# ---------- rating_line ----------
def test_rating_line_with_a_rating():
    assert boxdlist.rating_line(WITH_ID, {"tt0000001": (8.2, 850628)}) == "★ 8.2/10 (850k votes)"

def test_rating_line_without_the_rating_yet():
    assert boxdlist.rating_line(WITH_ID, {}) == ""

def test_rating_line_with_a_rating_for_another_movie():
    assert boxdlist.rating_line(WITH_ID, {"tt0000009": (8.2, 10)}) == ""

@pytest.mark.parametrize("imdb_id", [None, "", 123, ["tt1"]])
def test_rating_line_ignores_an_invalid_imdb_id(imdb_id):
    # the proxy sends null when TMDB has no id
    assert boxdlist.rating_line({"imdb_id": imdb_id}, {"tt1": (8.2, 10)}) == ""

def test_rating_line_without_the_imdb_key():
    # details saved before the proxy sent imdb_id
    assert boxdlist.rating_line({"genres": ["Comedy"]}, {"tt1": (8.2, 10)}) == ""

def test_rating_line_with_an_invalid_rating():
    assert boxdlist.rating_line(WITH_ID, {"tt0000001": (99, 10)}) == ""

# ---------- rating on its own line in the list ----------
def summary_with_rating(width):
    # one movie with details and a rating, drawn at the given width
    movie_item = movie("Amélie", "2001")
    cache = {boxdlist.movie_key(movie_item): {
        "genres": ["Science Fiction", "Adventure", "Mystery"], "runtime": 150,
        "imdb_id": "tt0000001", "overview": "A story."}}
    ratings = {"tt0000001": (8.2, 850628)}
    return boxdlist.build_summary([movie_item], 1, True, width, cache, set(), ratings)

def test_build_summary_puts_the_rating_on_its_own_line():
    lines = summary_with_rating(60)
    assert lines[3] == ("Science Fiction, Adventure, Mystery · 2h 30min", "meta")
    assert lines[4] == ("★ 8.2/10 (850k votes)", "meta")

def test_build_summary_never_cuts_the_rating_in_a_narrow_panel():
    lines = summary_with_rating(25)
    assert lines[3][0].endswith("...")                 # the genres are cut
    assert len(lines[3][0]) <= 25
    assert lines[4] == ("★ 8.2/10 (850k votes)", "meta")   # the rating is not

def test_build_summary_without_ratings_keeps_an_empty_rating_line(movies):
    # the new parameter is optional, so the old calls keep working
    cache = {boxdlist.movie_key(movies[0]): {**WITH_ID, "overview": "A story."}}
    lines = boxdlist.build_summary(movies[:1], 1, True, 30, cache, set())
    assert lines[3] == ("Comedy · 2h 02min", "meta")
    assert lines[4] == ("", "meta")

def test_build_summary_with_a_rating_for_another_movie(movies):
    cache = {boxdlist.movie_key(movies[0]): {**WITH_ID, "overview": "A story."}}
    lines = boxdlist.build_summary(movies[:1], 1, True, 30, cache, set(),
                                   {"tt0000009": (8.2, 10)})
    assert lines[4] == ("", "meta")

def test_build_summary_each_movie_takes_detail_lines(movies):
    lines = boxdlist.build_summary(movies[:2], 2, True, 30, {}, set())
    assert len(lines) == boxdlist.SUMMARY_HEADER_LINES + 2 * boxdlist.DETAIL_LINES
    
# ---------- show_status with keep ----------
def test_show_status_with_keep_does_not_clear_itself(app, monkeypatch):
    scheduled = []
    monkeypatch.setattr(app, "after",
                        lambda ms, func: scheduled.append((ms, func)) or "job")
    app._status_job = None
    app.show_status("Downloading...", keep=True)
    assert app.status.cget("text") == "Downloading..."
    assert scheduled == []   # no timer, so the text stays

def test_show_status_replaces_a_kept_message(app, monkeypatch):
    scheduled = []
    monkeypatch.setattr(app, "after",
                        lambda ms, func: scheduled.append((ms, func)) or "job")
    app._status_job = None
    app.show_status("Downloading...", keep=True)
    app.show_status("Ratings ready")
    assert app.status.cget("text") == "Ratings ready"
    assert len(scheduled) == 1   # the new message clears itself
    scheduled[0][1]()
    assert app.status.cget("text") == ""

def test_show_status_with_keep_cancels_the_pending_clear(app, monkeypatch):
    cancelled = []
    monkeypatch.setattr(app, "after", lambda ms, func: "job-1")
    monkeypatch.setattr(app, "after_cancel", lambda job: cancelled.append(job))
    app._status_job = None
    app.show_status("hello")
    app.show_status("Downloading...", keep=True)
    assert cancelled == ["job-1"]   # the old timer must not wipe the kept message
    
# ---------- rating on its own line in the panel ----------
def test_show_details_puts_the_rating_on_its_own_line(app):
    app.ratings = {"tt0000001": (8.2, 850628)}
    app.show_details(movie("Amélie", "2001"), {**WITH_ID, "overview": "A story."})
    assert panel_texts(app) == ("Amélie (2001)", "Comedy · 2h 02min", "A story.")
    assert app.details_rating.cget("text") == "★ 8.2/10 (850k votes)"

def test_show_details_without_the_rating_leaves_the_line_empty(app):
    app.show_details(movie("Amélie", "2001"), {**WITH_ID, "overview": "A story."})
    assert panel_texts(app)[1] == "Comedy · 2h 02min"
    assert app.details_rating.cget("text") == ""

def test_show_details_without_details_has_no_rating(app):
    app.ratings = {"tt0000001": (8.2, 850628)}
    app.show_details(movie("Amélie", "2001"), None)
    assert app.details_rating.cget("text") == ""

def test_show_details_not_found_has_no_rating(app):
    app.ratings = {"tt0000001": (8.2, 850628)}
    app.show_details(movie("Amélie", "2001"), dict(boxdlist.NOT_FOUND))
    assert app.details_rating.cget("text") == ""

def test_show_message_clears_the_rating(app):
    app.ratings = {"tt0000001": (8.2, 850628)}
    app.show_details(movie("Amélie", "2001"), {**WITH_ID, "overview": "A story."})
    app.show_message(movie("Blade Runner", "1982"), "Loading...")
    # the rating of the old movie must not stay under the new title
    assert app.details_rating.cget("text") == ""

def test_clear_details_clears_the_rating(app):
    app.ratings = {"tt0000001": (8.2, 850628)}
    app.show_details(movie("Amélie", "2001"), {**WITH_ID, "overview": "A story."})
    app.clear_details()
    assert app.details_rating.cget("text") == ""

# ---------- closing the window ----------
def test_on_close_closes_the_window_even_if_saving_fails(app, monkeypatch):
    closed = []
    monkeypatch.setattr(boxdlist, "read_config", lambda: {})
    def boom(data):
        raise RuntimeError("boom")
    monkeypatch.setattr(boxdlist, "write_config", boom)
    monkeypatch.setattr(app, "destroy", lambda: closed.append(1))
    with pytest.raises(RuntimeError):
        app.on_close()
    assert closed == [1]   # the window still closes

def test_on_close_closes_the_window_if_the_ratings_file_cannot_be_deleted(
        app, monkeypatch):
    closed = []
    monkeypatch.setattr(boxdlist, "read_config", lambda: {})
    monkeypatch.setattr(boxdlist, "write_config", lambda data: None)
    monkeypatch.setattr(app, "destroy", lambda: closed.append(1))
    class LockedFile:
        # like a file that Windows will not let us delete
        def unlink(self, missing_ok=False):
            raise PermissionError("in use")
    app.ratings_file = LockedFile()
    app.on_close()   # must not raise
    assert closed == [1]
    assert app.ratings_file is None

def test_discard_ratings_file_without_a_file_does_nothing(app):
    app.ratings_file = None
    app.discard_ratings_file()   # must not raise
    assert app.ratings_file is None
    
# ---------- mix_colors and skeleton_line ----------
@pytest.mark.parametrize("t, expected", [
    (0, "#000000"),
    (1, "#ffffff"),
    (0.5, "#808080"),   # 127.5 rounds to 128
])
def test_mix_colors(t, expected):
    assert boxdlist.mix_colors("#000000", "#ffffff", t) == expected

def test_mix_colors_keeps_two_digits_per_channel():
    # small values need a leading zero, like #0a
    assert boxdlist.mix_colors("#000000", "#0a0a0a", 1) == "#0a0a0a"

@pytest.mark.parametrize("width, fraction, expected", [
    (10, 0.5, 5),     # half of the line
    (10, 1.0, 10),    # the full line
    (10, 0.05, 1),    # never empty, at least one block
    (25, 0.35, 8),    # int() rounds down: 8.75 gives 8
])
def test_skeleton_line_length(width, fraction, expected):
    assert boxdlist.skeleton_line(width, fraction) == "█" * expected

# ---------- rating line in build_summary ----------
def summary_cache(movie_item, **extra):
    # up to date details (with an imdb id) for one movie
    return {boxdlist.movie_key(movie_item):
            {**WITH_ID, "overview": "A story.", **extra}}

def test_build_summary_rating_bar_while_ratings_are_pending(movies):
    cache = summary_cache(movies[0])
    lines = boxdlist.build_summary(movies[:1], 1, True, 30, cache, set(), {}, True)
    assert lines[4] == (boxdlist.skeleton_line(30, 0.35), "skeleton")
    assert len(lines) == boxdlist.SUMMARY_HEADER_LINES + boxdlist.DETAIL_LINES

def test_build_summary_no_rating_bar_when_ratings_are_not_pending(movies):
    cache = summary_cache(movies[0])
    lines = boxdlist.build_summary(movies[:1], 1, True, 30, cache, set(), {}, False)
    assert lines[4] == ("", "meta")

def test_build_summary_real_rating_wins_over_the_bar(movies):
    cache = summary_cache(movies[0])
    ratings = {"tt0000001": (8.2, 850628)}
    lines = boxdlist.build_summary(movies[:1], 1, True, 30, cache, set(), ratings, True)
    assert lines[4] == ("★ 8.2/10 (850k votes)", "meta")

def test_build_summary_no_rating_bar_without_imdb_id(movies):
    cache = {boxdlist.movie_key(movies[0]): {"genres": ["Comedy"], "imdb_id": None}}
    lines = boxdlist.build_summary(movies[:1], 1, True, 30, cache, set(), {}, True)
    assert lines[4] == ("", "meta")

def test_build_summary_no_rating_bar_for_not_found(movies):
    cache = {boxdlist.movie_key(movies[0]): dict(boxdlist.NOT_FOUND)}
    lines = boxdlist.build_summary(movies[:1], 1, True, 30, cache, set(), {}, True)
    assert lines[4] == ("", "meta")

# ---------- ratings_pending ----------
def test_ratings_pending_is_false_at_the_start(app):
    assert app.ratings_pending() is False

@pytest.mark.parametrize("attribute, value", [
    ("ratings_downloading", True),
    ("ratings_loading", True),
    ("ratings_file", Path("r.tsv.gz")),
])
def test_ratings_pending_is_true_while_ratings_are_on_their_way(app, attribute, value):
    setattr(app, attribute, value)
    assert app.ratings_pending() is True

# ---------- skeleton in the panel ----------
def test_details_arriving_hide_the_skeleton(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    assert app.skeleton.winfo_manager() == "pack"
    app._on_details_result(app.visible[0], DETAILS)
    assert app.skeleton.winfo_manager() == ""

def test_cached_movie_shows_no_skeleton(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    app.details_cache[boxdlist.movie_key(app.visible[0])] = DETAILS
    select_row(app, "0")
    assert app.skeleton.winfo_manager() == ""

def test_failed_details_hide_the_skeleton(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    app._on_details_result(app.visible[0], None)
    assert app.skeleton.winfo_manager() == ""
    assert panel_texts(app)[2] == "Could not load details."

def test_deselecting_hides_the_skeleton(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    app.clear_selection()
    app.on_select()
    assert app.skeleton.winfo_manager() == ""

# ---------- rating bar in the panel ----------
def test_rating_bar_replaces_the_rating_label_while_ratings_are_pending(
        app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    cached_with_id(app, app.visible[0])
    app.ratings_downloading = True
    select_row(app, "0")
    assert app.rating_bar.winfo_manager() == "pack"
    assert app.details_rating.winfo_manager() == ""

def test_no_rating_bar_when_ratings_are_not_pending(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    cached_with_id(app, app.visible[0])
    select_row(app, "0")
    assert app.rating_bar.winfo_manager() == ""
    assert app.details_rating.winfo_manager() == "pack"

def test_no_rating_bar_without_imdb_id(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    app.details_cache[boxdlist.movie_key(app.visible[0])] = {
        "genres": ["Comedy"], "imdb_id": None}   # TMDB has no id
    app.ratings_downloading = True
    select_row(app, "0")
    assert app.rating_bar.winfo_manager() == ""

def test_rating_arriving_swaps_the_bar_for_the_label(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    cached_with_id(app, app.visible[0])
    app.ratings_loading = True
    select_row(app, "0")
    assert app.rating_bar.winfo_manager() == "pack"
    app._on_ratings_result({"tt0000001": (8.2, 850628)})
    assert app.rating_bar.winfo_manager() == ""
    assert app.details_rating.winfo_manager() == "pack"
    assert app.details_rating.cget("text") == "★ 8.2/10 (850k votes)"

def test_failed_ratings_remove_the_rating_bar(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    cached_with_id(app, app.visible[0])
    app.ratings_loading = True
    select_row(app, "0")
    app._on_ratings_result(None)   # the read failed, nothing is coming
    assert app.rating_bar.winfo_manager() == ""
    assert app.details_rating.winfo_manager() == "pack"

def test_failed_ratings_download_removes_the_rating_bar(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    cached_with_id(app, app.visible[0])
    app.ratings_downloading = True
    select_row(app, "0")
    app._on_ratings_downloaded(None)
    assert app.rating_bar.winfo_manager() == ""

def test_a_new_selection_puts_the_rating_label_back(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    cached_with_id(app, app.visible[0])
    app.ratings_downloading = True
    select_row(app, "0")                  # the bar is showing
    app.details_cache[boxdlist.movie_key(app.visible[1])] = {**WITH_ID, "imdb_id": None}
    select_row(app, "1")                  # a movie that never gets a rating
    assert app.rating_bar.winfo_manager() == ""
    assert app.details_rating.winfo_manager() == "pack"

# ---------- skeleton in the list ----------
def test_list_shows_rating_bars_while_ratings_are_pending(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    set_space(app, monkeypatch, lines=40, width=30)
    app.set_movies(movies)
    cached_with_id(app, app.visible[0])
    cached_with_id(app, app.visible[1])
    app.ratings_downloading = True
    select_two(app)
    # both movies have details, so the only bars are the rating ones (10 blocks)
    assert "█" * 10 in summary_text(app)
    assert "█" * 11 not in summary_text(app)

def test_ratings_arriving_remove_the_rating_bars_from_the_list(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    set_space(app, monkeypatch, lines=40, width=30)
    app.set_movies(movies)
    cached_with_id(app, app.visible[0])
    cached_with_id(app, app.visible[1])
    app.ratings_loading = True
    select_two(app)
    app._on_ratings_result({"tt0000001": (8.2, 850628)})
    assert "█" not in summary_text(app)
    assert "★ 8.2/10 (850k votes)" in summary_text(app)

def test_failed_ratings_remove_the_rating_bars_from_the_list(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    set_space(app, monkeypatch, lines=40, width=30)
    app.set_movies(movies)
    cached_with_id(app, app.visible[0])
    cached_with_id(app, app.visible[1])
    app.ratings_loading = True
    select_two(app)
    assert "█" in summary_text(app)
    app._on_ratings_result(None)
    assert "█" not in summary_text(app)

def test_details_arriving_replace_the_list_bars(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    set_space(app, monkeypatch, lines=40, width=30)
    app.set_movies(movies)
    select_two(app)
    assert "█" in summary_text(app)
    app._on_details_result(app.visible[0], DETAILS)
    app._on_details_result(app.visible[1], DETAILS)
    assert "█" not in summary_text(app)

# ---------- pulse ----------
def test_skeleton_starts_the_pulse(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    assert app._pulse_job is not None

def test_cached_movie_does_not_start_the_pulse(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    app.details_cache[boxdlist.movie_key(app.visible[0])] = DETAILS
    select_row(app, "0")
    assert app._pulse_job is None

def test_details_arriving_stop_the_pulse(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    app._on_details_result(app.visible[0], DETAILS)
    assert app._pulse_job is None

def test_deselecting_stops_the_pulse(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    app.clear_selection()
    app.on_select()
    assert app._pulse_job is None

def test_rating_bar_starts_the_pulse(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    cached_with_id(app, app.visible[0])
    app.ratings_downloading = True
    select_row(app, "0")
    assert app._pulse_job is not None

def test_list_with_bars_starts_the_pulse(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    set_space(app, monkeypatch, lines=40)
    app.set_movies(movies)
    select_two(app)
    assert app._pulse_job is not None

def test_list_with_names_only_does_not_pulse(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    set_space(app, monkeypatch, lines=6)   # names only, so no bars
    app.set_movies(movies)
    select_two(app)
    assert app._pulse_job is None

def test_start_pulse_twice_keeps_one_timer(app):
    app.start_pulse()
    first = app._pulse_job
    app.start_pulse()
    assert app._pulse_job == first   # a second timer would have a new id

def test_stop_pulse_without_a_timer_does_not_crash(app):
    app.stop_pulse()
    assert app._pulse_job is None

def test_pulse_tick_changes_the_bar_color(app):
    # one step before the lightest point of the cycle
    app._pulse_phase = 0.5 - boxdlist.PULSE_MS / boxdlist.PULSE_CYCLE_MS
    app._pulse_tick()
    assert app.skeleton_bars[0].cget("bg").lower() == boxdlist.SCROLL.lower()
    assert app._pulse_job is not None   # the next tick is already scheduled

def test_stop_pulse_resets_the_color_and_the_phase(app):
    app._pulse_phase = 0.4
    app._pulse_tick()
    app.stop_pulse()
    assert app._pulse_phase == 0.0
    assert app.skeleton_bars[0].cget("bg").lower() == boxdlist.ROW_ALT.lower()
    assert app._pulse_job is None

def test_on_close_stops_the_pulse(app, monkeypatch):
    monkeypatch.setattr(boxdlist, "read_config", lambda: {})
    monkeypatch.setattr(boxdlist, "write_config", lambda data: None)
    monkeypatch.setattr(app, "destroy", lambda: None)
    app.start_pulse()
    app.on_close()
    assert app._pulse_job is None

# ---------- "not found" markers expire ----------
TODAY_NF = date(2026, 11, 24)

def stamped(day):
    # a "not found" marker like the app saves it now
    return {"not_found": True, "checked": day.isoformat()}

def test_not_found_without_a_date_is_expired():
    # saved by an older version, so it is asked again once
    assert boxdlist.not_found_expired(dict(boxdlist.NOT_FOUND), TODAY_NF) is True

def test_not_found_checked_at_the_limit_is_expired():
    assert boxdlist.not_found_expired(stamped(TODAY_NF - timedelta(days=5)), TODAY_NF) is True

def test_not_found_one_day_before_the_limit_is_not_expired():
    day = TODAY_NF - timedelta(days=boxdlist.NOT_FOUND_RETRY_DAYS - 1)
    assert boxdlist.not_found_expired(stamped(day), TODAY_NF) is False

def test_not_found_expires_at_the_limit():
    day = TODAY_NF - timedelta(days=boxdlist.NOT_FOUND_RETRY_DAYS)
    assert boxdlist.not_found_expired(stamped(day), TODAY_NF) is True

def test_not_found_with_a_future_date_is_expired():
    # the PC clock may have been changed
    assert boxdlist.not_found_expired(stamped(TODAY_NF + timedelta(days=3)), TODAY_NF) is True

@pytest.mark.parametrize("checked", ["banana", "", None, 5])
def test_not_found_with_a_broken_date_is_expired(checked):
    assert boxdlist.not_found_expired({"not_found": True, "checked": checked}, TODAY_NF) is True

def test_details_that_were_found_never_expire():
    assert boxdlist.not_found_expired({"imdb_id": "tt1"}, TODAY_NF) is False
    assert boxdlist.not_found_expired({}, TODAY_NF) is False

def test_drop_expired_not_found_keeps_everything_else():
    found = {"imdb_id": "tt1"}
    recent = stamped(TODAY_NF - timedelta(days=2))
    cache = {("A", "2000"): found,
             ("B", "2001"): dict(boxdlist.NOT_FOUND),   # no date: dropped
             ("C", "2002"): recent}
    assert boxdlist.drop_expired_not_found(cache, TODAY_NF) == {
        ("A", "2000"): found, ("C", "2002"): recent}

def test_drop_expired_not_found_does_not_change_the_original():
    cache = {("B", "2001"): dict(boxdlist.NOT_FOUND)}
    boxdlist.drop_expired_not_found(cache, TODAY_NF)
    assert len(cache) == 1

def test_not_found_result_is_stamped_with_today(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    app._on_details_result(app.visible[0], dict(boxdlist.NOT_FOUND))
    saved = app.details_cache[boxdlist.movie_key(app.visible[0])]
    assert saved == {"not_found": True, "checked": date.today().isoformat()}
    assert boxdlist.NOT_FOUND == {"not_found": True}   # the constant stays clean

def test_prefetch_skips_a_recent_not_found(app, movies):
    app.set_movies(movies)
    app.details_cache[boxdlist.movie_key(movies[0])] = stamped(date.today())
    app.prefetch_details()
    assert "Amélie" not in names(submitted_movies(app))

# ---------- ratings are looked up again for new films ----------
def test_ratings_need_refresh_when_the_ratings_are_old():
    assert boxdlist.ratings_need_refresh(None, TODAY_RATINGS, set(), {}) is True

def test_ratings_do_not_need_refresh_when_fresh_and_every_film_was_looked_up():
    ratings = {"tt1": (8.0, 10)}
    assert boxdlist.ratings_need_refresh(TODAY_RATINGS, TODAY_RATINGS, {"tt1"}, ratings) is False

def test_ratings_need_refresh_when_fresh_but_a_film_is_new():
    ratings = {"tt1": (8.0, 10)}
    assert boxdlist.ratings_need_refresh(
        TODAY_RATINGS, TODAY_RATINGS, {"tt1", "tt2"}, ratings) is True

def test_ratings_of_films_that_are_gone_do_not_trigger_a_refresh():
    ratings = {"tt1": (8.0, 10), "tt9": (7.0, 5)}   # tt9 left the list
    assert boxdlist.ratings_need_refresh(TODAY_RATINGS, TODAY_RATINGS, {"tt1"}, ratings) is False

def test_with_unrated_marks_adds_a_zero_rating_for_missing_ids():
    result = boxdlist.with_unrated_marks({"tt1": (8.3, 10)}, {"tt1", "tt2"})
    assert result == {"tt1": (8.3, 10), "tt2": (0.0, 0)}

def test_with_unrated_marks_does_not_change_the_original():
    original = {"tt1": (8.3, 10)}
    boxdlist.with_unrated_marks(original, {"tt2"})
    assert original == {"tt1": (8.3, 10)}

def test_unrated_mark_shows_no_rating():
    assert boxdlist.rating_line({"imdb_id": "tt2"}, {"tt2": (0.0, 0)}) == ""

def test_unrated_mark_survives_the_ratings_file(tmp_path, monkeypatch):
    ratings_cache_file(tmp_path, monkeypatch)
    boxdlist.write_ratings_cache({"tt2": (0.0, 0)}, date(2026, 11, 20))
    assert boxdlist.read_ratings_cache() == ({"tt2": (0.0, 0)}, date(2026, 11, 20))

def test_read_ratings_worker_marks_the_films_without_a_rating(app, monkeypatch):
    monkeypatch.setattr(boxdlist, "read_downloaded_ratings",
                        lambda path, wanted: {"tt1": (8.3, 10)})
    scheduled = []
    monkeypatch.setattr(app, "after",
                        lambda ms, func, *args: scheduled.append(args))
    app._read_ratings_worker({"tt1", "tt2"}, Path("r.tsv.gz"))
    assert scheduled == [({"tt1": (8.3, 10), "tt2": (0.0, 0)},)]

def test_update_ratings_downloads_when_fresh_ratings_miss_a_new_film(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    ratings_ready_app(app, movies)          # one film, imdb id tt0000001
    app.ratings_updated = date.today()      # fresh, but this id was never looked up
    app.update_ratings()
    assert len(started) == 1
    assert started[0].target == app._download_ratings_worker
    assert app.ratings_downloading is True

def test_update_ratings_does_not_download_for_a_film_marked_as_unrated(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    ratings_ready_app(app, movies)
    app.ratings_updated = date.today()
    app.ratings = {"tt0000001": (0.0, 0)}   # looked up, IMDb has no rating
    app.update_ratings()
    assert started == []

def test_start_ratings_download_can_be_forced(app, monkeypatch):
    started = fake_threads(monkeypatch)
    app.ratings_updated = date.today()
    app.start_ratings_download(force=True)   # fresh ratings, but forced
    assert len(started) == 1
    assert started[0].target == app._download_ratings_worker

# ---------- movie_genres ----------
@pytest.mark.parametrize("details, expected", [
    ({"genres": ["Comedy", "Romance"]}, ["Comedy", "Romance"]),
    ({"genres": ["Drama", 3]}, ["Drama"]),      # only text is kept
    ({"genres": "Drama"}, []),                  # should be a list
    ({"genres": None}, []),
    ({}, []),                                   # key missing
    (None, []),                                 # no details yet
    (dict(boxdlist.NOT_FOUND), []),             # TMDB does not know the movie
])
def test_movie_genres(details, expected):
    assert boxdlist.movie_genres(details) == expected

# ---------- movie_runtime ----------
@pytest.mark.parametrize("details, expected", [
    ({"runtime": 122}, 122),
    ({"runtime": 1}, 1),
    ({"runtime": 0}, None),         # TMDB sends 0 when it does not know
    ({"runtime": -5}, None),
    ({"runtime": None}, None),      # series have no runtime
    ({"runtime": "122"}, None),     # text is not trusted
    ({"runtime": 122.0}, None),     # not a whole number
    ({"runtime": True}, None),      # True counts as 1 in Python
    ({}, None),
    (None, None),
])
def test_movie_runtime(details, expected):
    assert boxdlist.movie_runtime(details) == expected

# ---------- movie_rating ----------
RATINGS = {"tt1": (8.2, 850628), "tt2": (0.0, 0)}

@pytest.mark.parametrize("details, expected", [
    ({"imdb_id": "tt1"}, 8.2),
    ({"imdb_id": "tt2"}, None),     # looked up, but IMDb has no rating
    ({"imdb_id": "tt9"}, None),     # id that was never looked up
    ({"imdb_id": None}, None),      # TMDB has no id
    ({"imdb_id": ["tt1"]}, None),   # strange value must not crash
    ({}, None),
    (None, None),
])
def test_movie_rating(details, expected):
    assert boxdlist.movie_rating(details, RATINGS) == expected

# ---------- filter_by_details ----------
def genre_cache(movies):
    # Amélie: Comedy + Romance, Blade Runner: Sci-Fi, Cidade de Deus: Crime + Drama
    # "No Year" has no details at all
    return {
        boxdlist.movie_key(movies[0]): {"genres": ["Comedy", "Romance"]},
        boxdlist.movie_key(movies[1]): {"genres": ["Science Fiction"]},
        boxdlist.movie_key(movies[2]): {"genres": ["Crime", "Drama"]},
    }

def test_filter_by_details_without_genres_keeps_everything(movies):
    # the filter is off, so even movies without details stay
    result = boxdlist.filter_by_details(movies, genre_cache(movies), [])
    assert result == movies

def test_filter_by_details_without_genres_returns_a_copy(movies):
    result = boxdlist.filter_by_details(movies, {}, [])
    assert result is not movies

def test_filter_by_details_one_genre(movies):
    result = boxdlist.filter_by_details(movies, genre_cache(movies), ["Drama"])
    assert names(result) == ["Cidade de Deus"]

def test_filter_by_details_needs_all_the_chosen_genres(movies):
    cache = genre_cache(movies)
    assert names(boxdlist.filter_by_details(movies, cache, ["Comedy", "Romance"])) == ["Amélie"]
    # Amélie has Comedy but not Drama, so nobody has both
    assert boxdlist.filter_by_details(movies, cache, ["Comedy", "Drama"]) == []

def test_filter_by_details_hides_movies_without_details(movies):
    result = boxdlist.filter_by_details(movies, genre_cache(movies), ["Comedy"])
    assert "No Year" not in names(result)

def test_filter_by_details_hides_the_not_found_marker(movies):
    cache = {boxdlist.movie_key(movies[0]): dict(boxdlist.NOT_FOUND)}
    assert boxdlist.filter_by_details(movies, cache, ["Comedy"]) == []

def test_filter_by_details_does_not_change_original_list(movies):
    original = list(movies)
    boxdlist.filter_by_details(movies, genre_cache(movies), ["Drama"])
    assert movies == original
    
# ---------- filter_by_details: runtime ----------
def runtime_cache(movies):
    # Amélie 90 min, Blade Runner 100 min, Cidade de Deus 120 min
    # "No Year" is like a series: details exist, but no runtime
    return {
        boxdlist.movie_key(movies[0]): {"genres": ["Comedy"], "runtime": 90},
        boxdlist.movie_key(movies[1]): {"genres": ["Science Fiction"], "runtime": 100},
        boxdlist.movie_key(movies[2]): {"genres": ["Drama"], "runtime": 120},
        boxdlist.movie_key(movies[3]): {"genres": ["Drama"], "runtime": None},
    }

def test_filter_by_details_runtime_min_only(movies):
    result = boxdlist.filter_by_details(movies, runtime_cache(movies), [], runtime_min=100)
    assert names(result) == ["Blade Runner", "Cidade de Deus"]

def test_filter_by_details_runtime_max_only(movies):
    result = boxdlist.filter_by_details(movies, runtime_cache(movies), [], runtime_max=100)
    assert names(result) == ["Amélie", "Blade Runner"]

def test_filter_by_details_runtime_range(movies):
    result = boxdlist.filter_by_details(movies, runtime_cache(movies), [],
                                        runtime_min=95, runtime_max=110)
    assert names(result) == ["Blade Runner"]

def test_filter_by_details_runtime_limits_are_included(movies):
    # exactly 100 minutes passes both as minimum and as maximum
    result = boxdlist.filter_by_details(movies, runtime_cache(movies), [],
                                        runtime_min=100, runtime_max=100)
    assert names(result) == ["Blade Runner"]

def test_filter_by_details_runtime_hides_movies_without_runtime(movies):
    # "No Year" has details but no runtime, like a series
    result = boxdlist.filter_by_details(movies, runtime_cache(movies), [], runtime_max=500)
    assert "No Year" not in names(result)

def test_filter_by_details_runtime_hides_movies_without_details(movies):
    cache = {boxdlist.movie_key(movies[0]): {"runtime": 90}}
    result = boxdlist.filter_by_details(movies, cache, [], runtime_max=500)
    assert names(result) == ["Amélie"]

def test_filter_by_details_runtime_min_zero_still_filters(movies):
    # 0 is a real limit, not "no limit": movies without runtime are hidden
    result = boxdlist.filter_by_details(movies, runtime_cache(movies), [], runtime_min=0)
    assert "No Year" not in names(result)
    assert len(result) == 3

def test_filter_by_details_without_runtime_limits_keeps_movies_without_runtime(movies):
    result = boxdlist.filter_by_details(movies, runtime_cache(movies), [])
    assert "No Year" in names(result)

def test_filter_by_details_combines_genre_and_runtime(movies):
    # Drama has Cidade de Deus (120) and No Year (no runtime)
    result = boxdlist.filter_by_details(movies, runtime_cache(movies), ["Drama"],
                                        runtime_max=130)
    assert names(result) == ["Cidade de Deus"]

def test_filter_by_details_runtime_does_not_change_original_list(movies):
    original = list(movies)
    boxdlist.filter_by_details(movies, runtime_cache(movies), [], runtime_max=100)
    assert movies == original
    
# ---------- filter_by_details: rating ----------
def rating_data(movies):
    # Amélie 8.0, Blade Runner 7.0, Cidade de Deus 6.0
    # "No Year" has an id, but IMDb has no rating for it: (0.0, 0)
    cache = {
        boxdlist.movie_key(movies[0]): {"genres": ["Comedy"], "runtime": 90, "imdb_id": "tt1"},
        boxdlist.movie_key(movies[1]): {"genres": ["Science Fiction"], "runtime": 100, "imdb_id": "tt2"},
        boxdlist.movie_key(movies[2]): {"genres": ["Drama"], "runtime": 120, "imdb_id": "tt3"},
        boxdlist.movie_key(movies[3]): {"genres": ["Drama"], "runtime": None, "imdb_id": "tt4"},
    }
    ratings = {"tt1": (8.0, 1000), "tt2": (7.0, 1000),
               "tt3": (6.0, 1000), "tt4": (0.0, 0)}
    return cache, ratings

def test_filter_by_details_rating_min_only(movies):
    cache, ratings = rating_data(movies)
    result = boxdlist.filter_by_details(movies, cache, [], ratings=ratings, rating_min=7.0)
    assert names(result) == ["Amélie", "Blade Runner"]

def test_filter_by_details_rating_max_only(movies):
    cache, ratings = rating_data(movies)
    result = boxdlist.filter_by_details(movies, cache, [], ratings=ratings, rating_max=7.0)
    assert names(result) == ["Blade Runner", "Cidade de Deus"]

def test_filter_by_details_rating_range(movies):
    cache, ratings = rating_data(movies)
    result = boxdlist.filter_by_details(movies, cache, [], ratings=ratings,
                                        rating_min=6.5, rating_max=7.5)
    assert names(result) == ["Blade Runner"]

def test_filter_by_details_rating_limits_are_included(movies):
    # exactly 7.0 passes both as minimum and as maximum
    cache, ratings = rating_data(movies)
    result = boxdlist.filter_by_details(movies, cache, [], ratings=ratings,
                                        rating_min=7.0, rating_max=7.0)
    assert names(result) == ["Blade Runner"]

def test_filter_by_details_rating_hides_unrated_movies(movies):
    # "No Year" is marked (0.0, 0), so it has no rating
    cache, ratings = rating_data(movies)
    result = boxdlist.filter_by_details(movies, cache, [], ratings=ratings, rating_max=10)
    assert "No Year" not in names(result)
    assert len(result) == 3

def test_filter_by_details_rating_hides_ids_that_were_never_looked_up(movies):
    cache, ratings = rating_data(movies)
    del ratings["tt1"]   # Amélie has an id, but no entry in the ratings
    result = boxdlist.filter_by_details(movies, cache, [], ratings=ratings, rating_max=10)
    assert "Amélie" not in names(result)

def test_filter_by_details_rating_hides_movies_without_details(movies):
    cache, ratings = rating_data(movies)
    del cache[boxdlist.movie_key(movies[0])]
    result = boxdlist.filter_by_details(movies, cache, [], ratings=ratings, rating_max=10)
    assert "Amélie" not in names(result)

def test_filter_by_details_rating_without_ratings_hides_everything(movies):
    # ratings=None must not crash: no ratings loaded yet means no rating known
    cache, _ = rating_data(movies)
    assert boxdlist.filter_by_details(movies, cache, [], rating_min=1.0) == []

def test_filter_by_details_rating_min_zero_still_filters(movies):
    # 0 is a real limit, not "no limit": unrated movies are hidden
    cache, ratings = rating_data(movies)
    result = boxdlist.filter_by_details(movies, cache, [], ratings=ratings, rating_min=0)
    assert "No Year" not in names(result)
    assert len(result) == 3

def test_filter_by_details_without_rating_limits_keeps_unrated_movies(movies):
    cache, ratings = rating_data(movies)
    result = boxdlist.filter_by_details(movies, cache, [], ratings=ratings)
    assert "No Year" in names(result)

def test_filter_by_details_combines_genre_runtime_and_rating(movies):
    # runtime_max=110 removes Cidade de Deus, rating_min=7.5 removes Blade Runner
    cache, ratings = rating_data(movies)
    result = boxdlist.filter_by_details(movies, cache, [], runtime_max=110,
                                        ratings=ratings, rating_min=7.5)
    assert names(result) == ["Amélie"]
    # adding a genre that Amélie does not have leaves nothing
    assert boxdlist.filter_by_details(movies, cache, ["Drama"], runtime_max=110,
                                      ratings=ratings, rating_min=7.5) == []

def test_filter_by_details_rating_does_not_change_original_list(movies):
    cache, ratings = rating_data(movies)
    original = list(movies)
    boxdlist.filter_by_details(movies, cache, [], ratings=ratings, rating_min=7.0)
    assert movies == original
    
# ---------- available_genres ----------
def test_available_genres_is_sorted_and_without_repeats(movies):
    cache = {boxdlist.movie_key(movies[0]): {"genres": ["Comedy", "Romance"]},
             boxdlist.movie_key(movies[2]): {"genres": ["Comedy", "Drama"]}}
    assert boxdlist.available_genres(movies, cache) == ["Comedy", "Drama", "Romance"]

def test_available_genres_ignores_movies_without_details(movies):
    assert boxdlist.available_genres(movies, {}) == []

def test_available_genres_ignores_movies_that_are_not_in_the_list(movies):
    # a deleted movie can still be in the cache
    cache = {("Deleted", "1999"): {"genres": ["Horror"]}}
    assert boxdlist.available_genres(movies, cache) == []
    
# ---------- genre chips ----------
def chip_texts(app):
    return [c.cget("text") for c in app.genre_chips.winfo_children()]

def test_genre_chips_show_the_chosen_genres(app):
    app.genre_vars["Comedy"] = tk.BooleanVar(value=True)
    app.genre_vars["Drama"] = tk.BooleanVar(value=False)
    app.on_genre_change()
    assert chip_texts(app) == ["Comedy  ✕"]
    app.genre_vars.clear()   # the window is shared, so leave it clean
    app.on_genre_change()

def test_remove_genre_unchecks_it_and_removes_the_chip(app):
    app.genre_vars["Comedy"] = tk.BooleanVar(value=True)
    app.on_genre_change()
    app.remove_genre("Comedy")
    assert app.genre_vars["Comedy"].get() is False
    assert chip_texts(app) == []
    app.genre_vars.clear()
    
# ---------- parse_number and number_range_error ----------
@pytest.mark.parametrize("text, expected", [
    ("90", 90.0), (" 7.5 ", 7.5), ("7,5", 7.5), ("0", 0.0),
    ("", None), ("abc", None), ("-1", None), ("nan", None), ("inf", None),
])
def test_parse_number(text, expected):
    assert boxdlist.parse_number(text) == expected

@pytest.mark.parametrize("low, high", [("", ""), ("90", ""), ("", "120"), ("90", "120"), ("90", "90")])
def test_number_range_error_valid(low, high):
    assert boxdlist.number_range_error(low, high, "Runtime") is None

def test_number_range_error_not_a_number():
    assert boxdlist.number_range_error("abc", "", "Runtime") == "Runtime must be a number"
    assert boxdlist.number_range_error("", "x", "Rating") == "Rating must be a number"

def test_number_range_error_inverted_range():
    assert boxdlist.number_range_error("120", "90", "Runtime") == "Runtime: 'From' is after 'to'"

# ---------- new filters in the interface ----------
def details_for_ui(app, movies):
    # Amélie: Comedy, 90 min, 8.0 | Blade Runner: Sci-Fi, 120 min, 6.0
    app.details_cache[boxdlist.movie_key(movies[0])] = {
        "genres": ["Comedy"], "runtime": 90, "imdb_id": "tt1"}
    app.details_cache[boxdlist.movie_key(movies[1])] = {
        "genres": ["Science Fiction"], "runtime": 120, "imdb_id": "tt2"}
    app.ratings = {"tt1": (8.0, 1000), "tt2": (6.0, 1000)}

def test_runtime_filter_changes_the_table(app, movies):
    app.set_movies(movies)
    details_for_ui(app, movies)
    app.runtime_max.set("100")
    app.update_list()
    assert table_names(app) == ["Amélie"]

def test_rating_filter_changes_the_table(app, movies):
    app.set_movies(movies)
    details_for_ui(app, movies)
    app.rating_min.set("7")
    app.update_list()
    assert table_names(app) == ["Amélie"]

def test_genre_filter_changes_the_table(app, movies):
    app.set_movies(movies)
    details_for_ui(app, movies)
    app.genre_vars["Science Fiction"] = tk.BooleanVar(value=True)
    app.update_list()
    assert table_names(app) == ["Blade Runner"]
    app.genre_vars.clear()   # the window is shared, so leave it clean

def test_invalid_runtime_shows_a_message_and_is_ignored(app, movies):
    app.set_movies(movies)
    app.runtime_min.set("abc")
    app.update_list()
    assert app.details_error.cget("text") == "Runtime must be a number"
    assert len(table_names(app)) == 4   # the filter was ignored

def test_valid_fields_clear_the_error_message(app, movies):
    app.set_movies(movies)
    app.runtime_min.set("abc")
    app.update_list()
    app.runtime_min.set("90")
    app.update_list()
    assert app.details_error.cget("text") == ""

def test_clear_filters_resets_the_new_filters(app, movies):
    app.set_movies(movies)
    details_for_ui(app, movies)
    app.genre_vars["Comedy"] = tk.BooleanVar(value=True)
    app.runtime_max.set("100")
    app.rating_min.set("7")
    app.clear_filters()
    assert app.runtime_min.get() == app.runtime_max.get() == ""
    assert app.rating_min.get() == app.rating_max.get() == ""
    assert app.selected_genres() == []
    assert chip_texts(app) == []
    assert len(table_names(app)) == 4
    app.genre_vars.clear()

def test_set_movies_resets_the_new_filters(app, movies):
    app.set_movies(movies)
    app.runtime_max.set("100")
    app.set_movies(movies)   # like importing a new CSV
    assert app.runtime_max.get() == ""
    
# ---------- the list refreshes when details and ratings arrive ----------
def refreshes(scheduled, app):
    # the scheduled calls that are the details refresh (show_status also uses after)
    return [ms for ms, func in scheduled if func == app.refresh_filtered_list]

def capture_after(app, monkeypatch):
    scheduled = []
    monkeypatch.setattr(app, "after",
                        lambda ms, func, *args: scheduled.append((ms, func)) or "job")
    app._refresh_job = None
    return scheduled

def test_filters_use_details(app):
    assert app.filters_use_details() is False
    app.runtime_max.set("100")
    assert app.filters_use_details() is True
    app.runtime_max.set("  ")   # only spaces is the same as empty
    assert app.filters_use_details() is False

def test_details_arriving_schedule_a_refresh_when_a_filter_is_on(app, movies, monkeypatch):
    app.set_movies(movies)
    app.runtime_max.set("100")
    scheduled = capture_after(app, monkeypatch)
    app._on_details_result(movies[0], DETAILS)
    assert refreshes(scheduled, app) == [boxdlist.DETAILS_REFRESH_MS]
    app._refresh_job = None   # the window is shared, so leave it clean

def test_details_arriving_without_filters_schedule_nothing(app, movies, monkeypatch):
    app.set_movies(movies)
    scheduled = capture_after(app, monkeypatch)
    app._on_details_result(movies[0], DETAILS)
    assert refreshes(scheduled, app) == []

def test_several_arrivals_schedule_only_one_refresh(app, movies, monkeypatch):
    app.set_movies(movies)
    app.runtime_max.set("100")
    scheduled = capture_after(app, monkeypatch)
    app._on_details_result(movies[0], DETAILS)
    app._on_details_result(movies[1], DETAILS)
    assert len(refreshes(scheduled, app)) == 1
    app._refresh_job = None

def test_ratings_arriving_schedule_a_refresh_when_a_filter_is_on(app, movies, monkeypatch):
    app.set_movies(movies)
    app.rating_min.set("7")
    scheduled = capture_after(app, monkeypatch)
    app._on_ratings_result({"tt1": (8.0, 10)})
    assert len(refreshes(scheduled, app)) == 1
    app._refresh_job = None

def test_refresh_shows_the_movies_that_now_match(app, movies):
    app.set_movies(movies)
    app.runtime_max.set("100")
    app.update_list()
    assert table_names(app) == []   # no details yet, so everything is hidden
    details_for_ui(app, movies)     # the details "arrive"
    app.refresh_filtered_list()
    assert table_names(app) == ["Amélie"]

def test_refresh_keeps_the_selection(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    details_for_ui(app, movies)
    app.runtime_max.set("130")   # Amélie (90) and Blade Runner (120) both match
    app.update_list()
    app.table.selection_set("1")   # Blade Runner
    app.refresh_filtered_list()
    selected = [app.table.item(r, "values")[0] for r in app.table.selection()]
    assert selected == ["Blade Runner"]
    assert app._refresh_job is None
    
# ---------- fetch_poster ----------
def test_fetch_poster_returns_the_image_bytes(monkeypatch):
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen",
                        fake_urlopen(b"image-bytes"))
    assert boxdlist.fetch_poster("/abc123.jpg") == b"image-bytes"

def test_fetch_poster_asks_for_the_right_address(monkeypatch):
    seen = capture_urls(monkeypatch, b"image-bytes")
    boxdlist.fetch_poster("/abc123.jpg")
    # base address + size + the path that the proxy sent
    assert seen == [boxdlist.POSTER_URL + "/abc123.jpg"]
    assert seen[0].endswith("/w185/abc123.jpg")

@pytest.mark.parametrize("poster_path", [
    None,           # the film has no poster
    "",             # empty text
    "abc.jpg",      # no "/" at the start
    123,            # not even text
    ["/a.jpg"],     # a list instead of text
])
def test_fetch_poster_invalid_path_returns_none_without_a_request(monkeypatch, poster_path):
    seen = capture_urls(monkeypatch)
    assert boxdlist.fetch_poster(poster_path) is None
    assert seen == []   # no point in asking the network

def test_fetch_poster_network_error_returns_none(monkeypatch):
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen",
                        raises(OSError("no internet")))
    assert boxdlist.fetch_poster("/abc123.jpg") is None

def test_fetch_poster_http_error_returns_none(monkeypatch):
    # HTTPError is a kind of OSError, so a 404 is covered too
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen",
                        raises(http_error(404)))
    assert boxdlist.fetch_poster("/abc123.jpg") is None

def test_fetch_poster_strange_address_returns_none(monkeypatch):
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen",
                        raises(ValueError("bad url")))
    assert boxdlist.fetch_poster("/abc123.jpg") is None

def test_fetch_poster_empty_answer_returns_none(monkeypatch):
    # an empty answer is not an image
    monkeypatch.setattr(boxdlist.urllib.request, "urlopen", fake_urlopen(b""))
    assert boxdlist.fetch_poster("/abc123.jpg") is None

# ---------- request_poster ----------
def test_request_poster_starts_a_thread(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.request_poster(movies[0], {"poster_path": "/a.jpg"})
    assert len(started) == 1
    assert started[0].target == app._poster_worker
    assert started[0].args == (movies[0], "/a.jpg")
    # the film is now marked as on its way
    assert boxdlist.movie_key(movies[0]) in app.posters_inflight

def test_request_poster_skips_a_poster_that_is_already_here(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.posters[boxdlist.movie_key(movies[0])] = b"x"
    app.request_poster(movies[0], {"poster_path": "/a.jpg"})
    assert started == []

def test_request_poster_skips_a_poster_already_on_its_way(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.posters_inflight.add(boxdlist.movie_key(movies[0]))
    app.request_poster(movies[0], {"poster_path": "/a.jpg"})
    assert started == []

def test_request_poster_skips_a_poster_that_failed(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.posters_failed.add(boxdlist.movie_key(movies[0]))
    app.request_poster(movies[0], {"poster_path": "/a.jpg"})
    assert started == []

@pytest.mark.parametrize("details", [
    {"poster_path": None},    # TMDB has no poster for this film
    {},                       # details saved before the proxy sent poster_path
    {"poster_path": 123},     # not even text
])
def test_request_poster_without_a_valid_path_asks_for_nothing(app, movies, monkeypatch, details):
    started = fake_threads(monkeypatch)
    app.request_poster(movies[0], details)
    assert started == []
    # it must not stay marked as "on its way" forever
    assert boxdlist.movie_key(movies[0]) not in app.posters_inflight

def test_request_poster_does_not_ask_twice(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.request_poster(movies[0], {"poster_path": "/a.jpg"})
    app.request_poster(movies[0], {"poster_path": "/a.jpg"})   # the first one is still running
    assert len(started) == 1
    
# ---------- _poster_worker ----------
def test_poster_worker_hands_the_result_to_the_main_thread(app, movies, monkeypatch):
    asked = []
    def fake_fetch(poster_path):
        asked.append(poster_path)
        return b"image-bytes"
    monkeypatch.setattr(boxdlist, "fetch_poster", fake_fetch)
    scheduled = []
    # capture after() instead of waiting for Tk to run it
    monkeypatch.setattr(app, "after",
                        lambda ms, func, *args: scheduled.append((ms, func, args)))
    app._poster_worker(movies[0], "/a.jpg")
    assert asked == ["/a.jpg"]
    assert scheduled == [(0, app._on_poster_result, (movies[0], b"image-bytes"))]

def test_poster_worker_passes_failures_on(app, movies, monkeypatch):
    monkeypatch.setattr(boxdlist, "fetch_poster", lambda poster_path: None)
    scheduled = []
    monkeypatch.setattr(app, "after",
                        lambda ms, func, *args: scheduled.append(args))
    app._poster_worker(movies[0], "/a.jpg")
    assert scheduled == [(movies[0], None)]

@pytest.mark.parametrize("error", [RuntimeError, tk.TclError])
def test_poster_worker_ignores_a_closed_window(app, movies, monkeypatch, error):
    monkeypatch.setattr(boxdlist, "fetch_poster", lambda poster_path: b"x")
    def window_is_gone(*args, **kwargs):
        raise error("window closed")
    monkeypatch.setattr(app, "after", window_is_gone)
    app._poster_worker(movies[0], "/a.jpg")   # must not raise
    
# ---------- _on_poster_result ----------
def test_poster_result_stores_the_image(app, movies):
    app._on_poster_result(movies[0], b"image-bytes")
    assert app.posters[boxdlist.movie_key(movies[0])] == b"image-bytes"

def test_poster_result_takes_the_movie_off_the_waiting_list(app, movies):
    key = boxdlist.movie_key(movies[0])
    app.posters_inflight.add(key)
    app._on_poster_result(movies[0], b"image-bytes")
    assert key not in app.posters_inflight

def test_poster_result_failure_marks_the_movie_as_failed(app, movies):
    key = boxdlist.movie_key(movies[0])
    app.posters_inflight.add(key)
    app._on_poster_result(movies[0], None)
    assert key in app.posters_failed
    assert key not in app.posters_inflight
    assert app.posters == {}   # nothing is stored for a failure

def test_poster_result_empty_answer_counts_as_a_failure(app, movies):
    app._on_poster_result(movies[0], b"")
    assert boxdlist.movie_key(movies[0]) in app.posters_failed
    assert app.posters == {}

def test_poster_result_without_a_waiting_entry_does_not_crash(app, movies):
    # the movie was never marked as on its way: discard must stay silent
    app._on_poster_result(movies[0], b"image-bytes")
    assert boxdlist.movie_key(movies[0]) not in app.posters_inflight

def test_poster_result_keeps_the_other_posters(app, movies):
    app.posters[boxdlist.movie_key(movies[1])] = b"other"
    app._on_poster_result(movies[0], b"image-bytes")
    assert app.posters[boxdlist.movie_key(movies[1])] == b"other"
    
# ---------- poster requested when a movie is selected ----------
def details_with_poster(app, movie_item, poster_path="/a.jpg"):
    # puts up to date details (with a poster path) in the cache
    app.details_cache[boxdlist.movie_key(movie_item)] = {
        **DETAILS, "imdb_id": "tt0000001", "poster_path": poster_path}

def test_selecting_a_cached_movie_asks_for_its_poster(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.set_movies(movies)
    details_with_poster(app, app.visible[0])
    select_row(app, "0")
    assert len(started) == 1
    assert started[0].target == app._poster_worker
    assert started[0].args == (app.visible[0], "/a.jpg")

def test_selecting_a_movie_without_poster_asks_for_nothing(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.set_movies(movies)
    details_with_poster(app, app.visible[0], poster_path=None)
    select_row(app, "0")
    assert started == []

def test_selecting_a_movie_with_a_poster_already_here_asks_for_nothing(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.set_movies(movies)
    details_with_poster(app, app.visible[0])
    app.posters[boxdlist.movie_key(app.visible[0])] = b"x"
    select_row(app, "0")
    assert started == []

def test_selecting_a_movie_without_details_asks_only_for_the_details(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    # the poster path is only known after the details arrive
    assert [t.target for t in started] == [app._details_worker]

def test_a_new_selection_retries_a_failed_poster(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.set_movies(movies)
    details_with_poster(app, app.visible[0])
    key = boxdlist.movie_key(app.visible[0])
    app.posters_failed.add(key)
    select_row(app, "0")
    assert key not in app.posters_failed
    assert len(started) == 1
    assert started[0].target == app._poster_worker

def test_selecting_several_movies_asks_for_no_posters(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    set_space(app, monkeypatch, lines=40)
    app.set_movies(movies)
    details_with_poster(app, app.visible[0])
    details_with_poster(app, app.visible[1])
    select_two(app)
    assert started == []
    
# ---------- poster requested when the details arrive ----------
def targets(started):
    # which functions the fake threads were going to run
    return [t.target for t in started]

def test_details_arriving_ask_for_the_poster(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")   # no details yet, so only the details request starts
    app._on_details_result(app.visible[0], {**DETAILS, "poster_path": "/a.jpg"})
    assert targets(started) == [app._details_worker, app._poster_worker]
    assert started[1].args == (app.visible[0], "/a.jpg")

def test_late_details_do_not_ask_for_the_poster(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "1")   # the user is now looking at another movie
    app._on_details_result(app.visible[0], {**DETAILS, "poster_path": "/a.jpg"})
    assert targets(started) == [app._details_worker]   # only the one from the selection

def test_prefetch_results_do_not_ask_for_posters(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.set_movies(movies)
    app.prefetch_total = 5   # more answers are still coming
    app.prefetch_done = 0
    # nothing is selected, like when a CSV was just imported
    for m in movies:
        app._on_prefetch_result(m, {**DETAILS, "poster_path": "/a.jpg"})
    assert started == []

def test_failed_details_do_not_ask_for_the_poster(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    app._on_details_result(app.visible[0], None)
    assert targets(started) == [app._details_worker]

def test_not_found_details_do_not_ask_for_the_poster(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    app._on_details_result(app.visible[0], dict(boxdlist.NOT_FOUND))
    assert targets(started) == [app._details_worker]

def test_details_without_a_poster_do_not_ask_for_it(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    app._on_details_result(app.visible[0], {**DETAILS, "poster_path": None})
    assert targets(started) == [app._details_worker]

def test_details_arriving_with_several_movies_selected_ask_for_no_poster(
        app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    set_space(app, monkeypatch, lines=40)
    app.set_movies(movies)
    select_two(app)
    app._on_details_result(app.visible[0], {**DETAILS, "poster_path": "/a.jpg"})
    assert app._poster_worker not in targets(started)
    
# ---------- load_poster_image ----------
def make_png(width=100, height=150, mode="RGB"):
    # a small real image, so the tests do not need a file
    buffer = io.BytesIO()
    boxdlist.Image.new(mode, (width, height), "red").save(buffer, format="PNG")
    return buffer.getvalue()

def test_load_poster_image_scales_to_the_width_and_keeps_the_ratio():
    image = boxdlist.load_poster_image(make_png(100, 150), 50)
    assert image.size == (50, 75)

def test_load_poster_image_gives_an_rgb_image():
    # a PNG with transparency must still become a plain RGB image
    image = boxdlist.load_poster_image(make_png(mode="RGBA"), 50)
    assert image.mode == "RGB"

@pytest.mark.parametrize("data", [b"", b"this is not an image", make_png()[:20]])
def test_load_poster_image_broken_data_returns_none(data):
    assert boxdlist.load_poster_image(data, 50) is None

# ---------- poster in the panel ----------
def manager(widget):
    # "pack" when the widget is on the screen, "" when it is not
    return widget.winfo_manager()

def select_with_poster(app, monkeypatch, poster_in_memory=False):
    # selects a movie that has details and a poster path
    fake_threads(monkeypatch)
    app.set_movies(movies_for_poster())
    details_with_poster(app, app.visible[0])
    if poster_in_memory:
        app.posters[boxdlist.movie_key(app.visible[0])] = make_png()
    select_row(app, "0")
    return app.visible[0]

def movies_for_poster():
    return [movie("Amélie", "2001"), movie("Blade Runner", "1982")]

def test_poster_in_memory_is_shown_in_the_panel(app, monkeypatch):
    select_with_poster(app, monkeypatch, poster_in_memory=True)
    assert manager(app.poster_label) == "pack"
    assert manager(app.poster_bar) == ""
    assert app.poster_photo is not None   # the reference that keeps the image alive

def test_grey_block_shows_while_the_poster_loads(app, monkeypatch):
    select_with_poster(app, monkeypatch)
    assert manager(app.poster_bar) == "pack"
    assert manager(app.poster_label) == ""
    assert app._pulse_job is not None

def test_poster_arriving_swaps_the_block_for_the_image(app, monkeypatch):
    item = select_with_poster(app, monkeypatch)
    app._on_poster_result(item, make_png())
    assert manager(app.poster_label) == "pack"
    assert manager(app.poster_bar) == ""
    assert app._pulse_job is None   # nothing is loading anymore

def test_failed_poster_removes_the_block(app, monkeypatch):
    item = select_with_poster(app, monkeypatch)
    app._on_poster_result(item, None)
    assert manager(app.poster_label) == ""
    assert manager(app.poster_bar) == ""
    assert app._pulse_job is None

def test_broken_poster_data_shows_nothing_and_does_not_crash(app, monkeypatch):
    item = select_with_poster(app, monkeypatch)
    app._on_poster_result(item, b"this is not an image")
    assert manager(app.poster_label) == ""
    assert manager(app.poster_bar) == ""

def test_movie_without_poster_shows_nothing(app, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies_for_poster())
    details_with_poster(app, app.visible[0], poster_path=None)
    select_row(app, "0")
    assert manager(app.poster_label) == ""
    assert manager(app.poster_bar) == ""

def test_late_poster_does_not_touch_the_panel(app, monkeypatch):
    item = select_with_poster(app, monkeypatch)
    select_row(app, "1")   # the user moved to another movie
    app._on_poster_result(item, make_png())
    assert manager(app.poster_label) == ""
    # but the image is kept, so going back is instant
    assert boxdlist.movie_key(item) in app.posters

def test_selecting_another_movie_hides_the_old_poster(app, monkeypatch):
    select_with_poster(app, monkeypatch, poster_in_memory=True)
    select_row(app, "1")   # no details yet, so the skeleton shows
    assert manager(app.poster_label) == ""
    assert manager(app.poster_bar) == ""

def test_deselecting_hides_the_poster(app, monkeypatch):
    select_with_poster(app, monkeypatch, poster_in_memory=True)
    app.clear_selection()
    app.on_select()
    assert manager(app.poster_label) == ""

def test_going_back_to_a_movie_shows_its_poster_without_a_request(app, monkeypatch):
    item = select_with_poster(app, monkeypatch, poster_in_memory=True)
    select_row(app, "1")
    started = fake_threads(monkeypatch)
    select_row(app, "0")
    assert manager(app.poster_label) == "pack"
    assert started == []   # the poster was already in memory

# ---------- the pulse and the poster block ----------
def test_stop_pulse_if_idle_stops_when_nothing_is_loading(app):
    app.start_pulse()
    app.stop_pulse_if_idle()
    assert app._pulse_job is None

def test_stop_pulse_if_idle_keeps_going_while_the_text_skeleton_shows(
        app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")   # no details, so the text skeleton is on the screen
    app.stop_pulse_if_idle()
    assert app._pulse_job is not None

def test_poster_arriving_keeps_the_pulse_while_the_rating_is_pending(app, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies_for_poster())
    details_with_poster(app, app.visible[0])
    app.ratings_downloading = True   # the rating bar is on the screen
    select_row(app, "0")
    app._on_poster_result(app.visible[0], make_png())
    assert manager(app.rating_bar) == "pack"
    assert app._pulse_job is not None   # the rating bar still needs to pulse

def test_poster_block_is_painted_by_the_pulse(app):
    app._pulse_phase = 0.5 - boxdlist.PULSE_MS / boxdlist.PULSE_CYCLE_MS
    app._pulse_tick()
    assert app.poster_bar.cget("bg").lower() == boxdlist.SCROLL.lower()
    
# ---------- load_poster_image with a maximum height ----------
def test_load_poster_image_without_a_max_height_is_unchanged():
    assert boxdlist.load_poster_image(make_png(100, 150), 50).size == (50, 75)

def test_load_poster_image_shrinks_to_the_max_height_and_keeps_the_ratio():
    # 50 wide would be 75 high, but only 50 fit: the width follows (100:150 = 33:50)
    assert boxdlist.load_poster_image(make_png(100, 150), 50, 50).size == (33, 50)

def test_load_poster_image_big_max_height_changes_nothing():
    assert boxdlist.load_poster_image(make_png(100, 150), 50, 500).size == (50, 75)

def test_load_poster_image_max_height_zero_never_gives_an_empty_image():
    # a size of 0 would crash, so the minimum is 1x1
    assert boxdlist.load_poster_image(make_png(100, 150), 50, 0).size == (1, 1)

# ---------- the whole synopsis is remembered ----------
def test_show_details_remembers_the_whole_synopsis(app):
    app.show_details(movie("Amélie", "2001"), {**DETAILS, "overview": "  A story.  "})
    assert app.overview_full == "A story."

def test_show_details_without_synopsis_remembers_the_fallback_text(app):
    app.show_details(movie("Amélie", "2001"), None)
    assert app.overview_full == "No synopsis available."

def test_show_message_remembers_its_text(app):
    app.show_message(movie("Amélie", "2001"), "Loading...")
    assert app.overview_full == "Loading..."

def test_clear_details_forgets_the_synopsis(app):
    app.show_details(movie("Amélie", "2001"), DETAILS)
    app.clear_details()
    assert app.overview_full == ""

# ---------- panel_free_height ----------
def test_panel_free_height_without_a_size_returns_none(app, monkeypatch):
    monkeypatch.setattr(app.single_view, "winfo_height", lambda: 1)
    assert app.panel_free_height() is None

def test_panel_free_height_subtracts_the_other_labels_and_the_margin(app, monkeypatch):
    def part(height):
        # looks like a widget that asks for 'height' pixels
        return SimpleNamespace(winfo_reqheight=lambda: height)
    monkeypatch.setattr(app.single_view, "winfo_height", lambda: 400)
    # the synopsis and the poster must not be counted, they are what we are fitting
    monkeypatch.setattr(app.single_view, "pack_slaves",
                        lambda: [part(50), part(30), app.details_overview,
                                 app.poster_label, app.poster_bar])
    assert app.panel_free_height() == 400 - 80 - app.px(boxdlist.PANEL_MARGIN)

# ---------- fit_overview ----------
def fake_text_height(app, monkeypatch):
    # one pixel per character, so the tests do not depend on the font
    monkeypatch.setattr(app.details_overview, "winfo_reqheight",
                        lambda: len(app.details_overview.cget("text")))

def test_fit_overview_without_a_limit_shows_the_whole_text(app, monkeypatch):
    fake_text_height(app, monkeypatch)
    app.overview_full = "word " * 40
    app.fit_overview(None)
    assert app.details_overview.cget("text") == "word " * 40

def test_fit_overview_keeps_the_text_when_it_fits(app, monkeypatch):
    fake_text_height(app, monkeypatch)
    app.overview_full = "A short story."
    app.fit_overview(1000)
    assert app.details_overview.cget("text") == "A short story."

def test_fit_overview_cuts_a_long_text_with_dots(app, monkeypatch):
    fake_text_height(app, monkeypatch)
    app.overview_full = "word " * 40   # 200 characters
    app.fit_overview(50)
    shown = app.details_overview.cget("text")
    assert shown.endswith("...")
    assert shown.startswith("word")
    assert len(shown) <= 50

def test_fit_overview_gives_the_whole_text_back_when_there_is_more_room(app, monkeypatch):
    # like making the window taller again
    fake_text_height(app, monkeypatch)
    app.overview_full = "word " * 40
    app.fit_overview(50)
    app.fit_overview(1000)
    assert app.details_overview.cget("text") == "word " * 40

def test_fit_overview_with_no_room_at_all_does_not_crash(app, monkeypatch):
    fake_text_height(app, monkeypatch)
    app.overview_full = "word " * 40
    app.fit_overview(0)
    assert app.details_overview.cget("text") == "..."

def test_fit_overview_with_an_empty_text_does_nothing(app, monkeypatch):
    fake_text_height(app, monkeypatch)
    app.overview_full = ""
    app.fit_overview(10)
    assert app.details_overview.cget("text") == ""

# ---------- the poster follows the size of the panel ----------
def fake_panel(app, monkeypatch, free, text_height):
    # a movie that is selected, with a panel that has 'free' pixels for the
    # synopsis and the poster, and a whole synopsis that needs 'text_height'
    item = movie("Amélie", "2001")
    app.details_target = item
    app.overview_full = "A story and a little more."
    monkeypatch.setattr(app, "panel_free_height", lambda: free)
    monkeypatch.setattr(app.details_overview, "winfo_reqheight", lambda: text_height)
    return item

def test_poster_takes_what_is_left_when_the_whole_text_fits(app, monkeypatch):
    free, text_height = app.px(300), app.px(100)
    item = fake_panel(app, monkeypatch, free, text_height)
    app.posters[boxdlist.movie_key(item)] = make_png()
    app.update_poster(item)
    assert app.poster_photo.height() == free - text_height
    assert app.details_overview.cget("text") == "A story and a little more."   # not cut

def test_poster_gets_a_minimum_and_the_text_is_cut_when_space_is_tight(app, monkeypatch):
    free, text_height = app.px(90), app.px(300)
    item = fake_panel(app, monkeypatch, free, text_height)
    app.posters[boxdlist.movie_key(item)] = make_png()
    app.update_poster(item)
    assert app.poster_photo.height() == app.px(boxdlist.POSTER_MIN_HEIGHT)
    assert app.details_overview.cget("text").endswith("...")   # the text gave way

def test_poster_is_hidden_when_not_even_one_line_of_text_would_fit(app, monkeypatch):
    item = fake_panel(app, monkeypatch, app.px(30), app.px(300))
    app.posters[boxdlist.movie_key(item)] = make_png()
    app.update_poster(item)
    assert app.poster_label.winfo_manager() == ""
    assert app.poster_bar.winfo_manager() == ""

def test_grey_block_has_the_shape_of_a_poster_and_fits_the_room(app, monkeypatch):
    free, text_height = app.px(300), app.px(100)
    item = fake_panel(app, monkeypatch, free, text_height)
    app.posters_inflight.add(boxdlist.movie_key(item))
    app.update_poster(item)
    height = free - text_height
    assert app.poster_bar.winfo_manager() == "pack"
    assert int(str(app.poster_bar.cget("height"))) == height
    assert int(str(app.poster_bar.cget("width"))) == round(height / 1.5)   # 2:3 like a poster

def test_update_poster_ignores_a_movie_that_is_not_selected(app, monkeypatch):
    item = fake_panel(app, monkeypatch, app.px(300), app.px(100))
    app.details_target = movie("Other", "1999")   # the user moved on
    app.posters[boxdlist.movie_key(item)] = make_png()
    app.update_poster(item)
    assert app.poster_label.winfo_manager() == ""

# ---------- refitting when the window changes size ----------
def test_panel_listens_to_the_window_size(app):
    assert app.single_view.bind("<Configure>") != ""

def test_schedule_fit_waits_a_moment(app, monkeypatch):
    scheduled = []
    monkeypatch.setattr(app, "after",
                        lambda ms, func, *args: scheduled.append((ms, func)) or "job")
    app._fit_job = None
    app.schedule_fit()
    assert scheduled == [(100, app.refit_panel)]
    app._fit_job = None   # the window is shared, so leave it clean

def test_schedule_fit_twice_keeps_only_the_last_timer(app, monkeypatch):
    jobs = iter(["job-1", "job-2"])
    cancelled = []
    monkeypatch.setattr(app, "after", lambda ms, func, *args: next(jobs))
    monkeypatch.setattr(app, "after_cancel", lambda job: cancelled.append(job))
    app._fit_job = None
    app.schedule_fit()
    app.schedule_fit()   # the window is still being dragged
    assert cancelled == ["job-1"]
    assert app._fit_job == "job-2"
    app._fit_job = None

def test_refit_panel_redraws_the_selected_movie(app, monkeypatch):
    item = movie("Amélie", "2001")
    app.details_target = item
    app._fit_job = "job"
    called = []
    monkeypatch.setattr(app, "update_poster", lambda m: called.append(m))
    app.refit_panel()
    assert called == [item]
    assert app._fit_job is None

def test_refit_panel_with_nothing_selected_does_nothing(app, monkeypatch):
    called = []
    monkeypatch.setattr(app, "update_poster", lambda m: called.append(m))
    app.refit_panel()
    assert called == []

def test_on_close_cancels_the_pending_refit(app, monkeypatch):
    monkeypatch.setattr(boxdlist, "read_config", lambda: {})
    monkeypatch.setattr(boxdlist, "write_config", lambda data: None)
    monkeypatch.setattr(app, "destroy", lambda: None)
    cancelled = []
    monkeypatch.setattr(app, "after_cancel", lambda job: cancelled.append(job))
    app._fit_job = "job"
    app.on_close()
    assert "job" in cancelled
    app._fit_job = None

# ---------- the bottom bar never disappears ----------
def test_bottom_bar_is_packed_before_the_table(app):
    bottom = app.random_button.master   # the frame that holds the buttons
    middle = app.table.master
    order = app.pack_slaves()
    # a small window takes space from the table, never from the buttons
    assert order.index(bottom) < order.index(middle)
    assert bottom.pack_info()["side"] == "bottom"
    
# ---------- genre filter: match any ----------
def test_filter_by_details_match_any_genre(movies):
    # Amélie has Comedy, Cidade de Deus has Drama, nobody has both
    result = boxdlist.filter_by_details(movies, genre_cache(movies),
                                        ["Comedy", "Drama"], match_any=True)
    assert names(result) == ["Amélie", "Cidade de Deus"]

def test_filter_by_details_match_all_is_still_the_default(movies):
    result = boxdlist.filter_by_details(movies, genre_cache(movies), ["Comedy", "Drama"])
    assert result == []

def test_filter_by_details_match_any_with_one_genre_is_the_same_as_all(movies):
    cache = genre_cache(movies)
    assert (boxdlist.filter_by_details(movies, cache, ["Drama"], match_any=True)
            == boxdlist.filter_by_details(movies, cache, ["Drama"]))

def test_filter_by_details_match_any_without_genres_keeps_everything(movies):
    result = boxdlist.filter_by_details(movies, genre_cache(movies), [], match_any=True)
    assert result == movies

def test_filter_by_details_match_any_hides_movies_without_details(movies):
    result = boxdlist.filter_by_details(movies, genre_cache(movies),
                                        ["Comedy", "Drama"], match_any=True)
    assert "No Year" not in names(result)

def test_filter_by_details_match_any_combines_with_runtime(movies):
    # Comedy (90 min) or Drama (120 min), but only up to 100 minutes
    result = boxdlist.filter_by_details(movies, runtime_cache(movies),
                                        ["Comedy", "Drama"], runtime_max=100,
                                        match_any=True)
    assert names(result) == ["Amélie"]

def test_match_any_genre_changes_the_table(app, movies):
    app.set_movies(movies)
    details_for_ui(app, movies)   # Amélie is Comedy, Blade Runner is Science Fiction
    app.genre_vars["Comedy"] = tk.BooleanVar(value=True)
    app.genre_vars["Science Fiction"] = tk.BooleanVar(value=True)
    app.update_list()
    assert table_names(app) == []   # nobody has both
    app.genre_any.set(True)
    app.update_list()
    assert table_names(app) == ["Amélie", "Blade Runner"]
    app.genre_vars.clear()   # the window is shared, so leave it clean
    app.genre_any.set(False)

def test_clear_filters_resets_match_any(app, movies):
    app.set_movies(movies)
    app.genre_any.set(True)
    app.clear_filters()
    assert app.genre_any.get() is False
    
# ---------- imdb_url ----------
@pytest.mark.parametrize("details, expected", [
    ({"imdb_id": "tt0211915"}, "https://www.imdb.com/title/tt0211915/"),
    ({"imdb_id": None}, None),               # TMDB has no id
    ({"imdb_id": ""}, None),                 # empty text
    ({"imdb_id": 123}, None),                # not even text
    ({"imdb_id": ["tt1"]}, None),            # a list instead of text
    ({"imdb_id": "abc"}, None),              # text, but not an IMDb id
    ({"genres": ["Comedy"]}, None),          # saved before imdb_id existed
    ({}, None),
    (None, None),                            # no details yet
    (dict(boxdlist.NOT_FOUND), None),        # TMDB does not know the movie
])
def test_imdb_url(details, expected):
    assert boxdlist.imdb_url(details) == expected
    
# ---------- open on IMDb ----------
def test_open_imdb_opens_the_page(app, movies, monkeypatch):
    opened = fake_browser(monkeypatch)
    app.set_movies(movies)
    app.details_cache[boxdlist.movie_key(app.visible[0])] = {"imdb_id": "tt0211915"}
    app.table.selection_set("0")
    app.open_imdb()
    assert opened == ["https://www.imdb.com/title/tt0211915/"]

def test_open_imdb_without_details_shows_message(app, movies, monkeypatch):
    opened = fake_browser(monkeypatch)
    shown = []
    monkeypatch.setattr(boxdlist.messagebox, "showinfo",
                        lambda *args, **kwargs: shown.append(args))
    app.set_movies(movies)
    app.table.selection_set("0")   # no details in the cache
    app.open_imdb()
    assert opened == []
    assert len(shown) == 1
    assert shown[0][1] == "No IMDb page for this movie yet."

def test_open_imdb_without_imdb_id_shows_message(app, movies, monkeypatch):
    opened = fake_browser(monkeypatch)
    shown = []
    monkeypatch.setattr(boxdlist.messagebox, "showinfo",
                        lambda *args, **kwargs: shown.append(args))
    app.set_movies(movies)
    # TMDB knows the movie but has no IMDb id
    app.details_cache[boxdlist.movie_key(app.visible[0])] = {"imdb_id": None}
    app.table.selection_set("0")
    app.open_imdb()
    assert opened == []
    assert len(shown) == 1

def test_open_imdb_without_selection_does_nothing(app, movies, monkeypatch):
    opened = fake_browser(monkeypatch)
    app.set_movies(movies)
    app.open_imdb()
    assert opened == []

def test_right_click_menu_has_open_on_imdb(app):
    # index() raises an error if the entry does not exist
    assert app.menu.index("Open on IMDb") is not None
    
# ---------- sort by runtime and rating ----------
def test_sort_by_runtime(movies):
    result = sort_movies(movies, "runtime", False, runtime_cache(movies))
    assert names(result) == ["Amélie", "Blade Runner", "Cidade de Deus", "No Year"]

def test_sort_by_runtime_reversed_keeps_missing_at_the_end(movies):
    # "No Year" has no runtime, so it stays last even when reversed
    result = sort_movies(movies, "runtime", True, runtime_cache(movies))
    assert names(result) == ["Cidade de Deus", "Blade Runner", "Amélie", "No Year"]

def test_sort_by_runtime_puts_movies_without_details_at_the_end(movies):
    cache = {boxdlist.movie_key(movies[2]): {"runtime": 120}}
    result = sort_movies(movies, "runtime", False, cache)
    assert names(result)[0] == "Cidade de Deus"
    assert len(result) == 4

def test_sort_by_runtime_without_cache_keeps_the_order(movies):
    assert names(sort_movies(movies, "runtime", False)) == names(movies)

def test_sort_by_rating(movies):
    cache, ratings = rating_data(movies)
    result = sort_movies(movies, "rating", False, cache, ratings)
    assert names(result) == ["Cidade de Deus", "Blade Runner", "Amélie", "No Year"]

def test_sort_by_rating_reversed_keeps_unrated_at_the_end(movies):
    # "No Year" is marked (0.0, 0), so it has no rating
    cache, ratings = rating_data(movies)
    result = sort_movies(movies, "rating", True, cache, ratings)
    assert names(result) == ["Amélie", "Blade Runner", "Cidade de Deus", "No Year"]

def test_sort_by_rating_without_ratings_keeps_the_order(movies):
    cache, _ = rating_data(movies)
    assert names(sort_movies(movies, "rating", False, cache)) == names(movies)
    
# ---------- runtime and rating columns ----------
def test_runtime_and_rating_are_table_columns():
    ids = [c[0] for c in boxdlist.COLUMNS]
    assert "runtime" in ids and "rating" in ids

def test_saved_sort_by_the_new_columns_is_valid():
    assert valid_sort_column("runtime") == "runtime"
    assert valid_sort_column("rating") == "rating"
    assert initial_sort({"sort_column": "rating", "reverse_order": True}) == ("rating", True)

def test_table_shows_runtime_and_rating(app, movies):
    app.set_movies(movies)
    details_for_ui(app, movies)   # Amélie: 90 min, 8.0
    app.update_list()
    assert app.table.set("0", "runtime") == "1h 30min"
    assert app.table.set("0", "rating") == "8.0"

def test_table_shows_the_empty_mark_without_details(app, movies):
    app.set_movies(movies)
    details_for_ui(app, movies)
    app.update_list()
    # Cidade de Deus has no details
    assert app.table.set("2", "runtime") == boxdlist.EMPTY
    assert app.table.set("2", "rating") == boxdlist.EMPTY

def test_sort_table_by_runtime_keeps_missing_at_the_end(app, movies):
    app.set_movies(movies)
    details_for_ui(app, movies)
    app.sort("runtime")
    assert table_names(app)[:2] == ["Amélie", "Blade Runner"]
    assert len(table_names(app)) == 4

def test_sort_table_by_rating_reversed_keeps_missing_at_the_end(app, movies):
    app.set_movies(movies)
    details_for_ui(app, movies)   # Amélie 8.0, Blade Runner 6.0
    app.sort("rating")
    app.sort("rating")            # second click reverses
    assert table_names(app)[:2] == ["Amélie", "Blade Runner"]

def test_refresh_cells_fills_the_new_data(app, movies):
    app.set_movies(movies)
    assert app.table.set("0", "runtime") == boxdlist.EMPTY
    details_for_ui(app, movies)   # the details "arrive"
    app.refresh_cells()
    assert app.table.set("0", "runtime") == "1h 30min"
    assert app.table.set("0", "rating") == "8.0"

def cell_refreshes(scheduled, app):
    return [ms for ms, func in scheduled if func == app.refresh_cells]

def test_details_arriving_schedule_one_cells_update(app, movies, monkeypatch):
    app.set_movies(movies)
    scheduled = capture_after(app, monkeypatch)
    app._cells_job = None
    app._on_details_result(movies[0], DETAILS)
    app._on_details_result(movies[1], DETAILS)
    assert cell_refreshes(scheduled, app) == [boxdlist.DETAILS_REFRESH_MS]
    assert refreshes(scheduled, app) == []   # no full rebuild needed
    app._cells_job = None

def test_details_arriving_while_sorted_by_runtime_rebuild_the_list(app, movies, monkeypatch):
    app.set_movies(movies)
    app.sort_column = "runtime"
    scheduled = capture_after(app, monkeypatch)
    app._on_details_result(movies[0], DETAILS)
    assert refreshes(scheduled, app) == [boxdlist.DETAILS_REFRESH_MS]
    assert cell_refreshes(scheduled, app) == []
    app._refresh_job = None

def test_on_close_cancels_the_pending_cells_update(app, monkeypatch):
    monkeypatch.setattr(boxdlist, "read_config", lambda: {})
    monkeypatch.setattr(boxdlist, "write_config", lambda data: None)
    monkeypatch.setattr(app, "destroy", lambda: None)
    cancelled = []
    monkeypatch.setattr(app, "after_cancel", lambda job: cancelled.append(job))
    app._cells_job = "job"
    app.on_close()
    assert "job" in cancelled
    app._cells_job = None
    
# ---------- random_pool ----------
def test_random_pool_uses_the_selection_when_several_are_selected(movies):
    selected = [movies[0], movies[2]]
    assert boxdlist.random_pool(movies, selected, None, None) == selected

def test_random_pool_with_one_selected_uses_every_visible_movie(movies):
    assert boxdlist.random_pool(movies, [movies[0]], None, None) == movies

def test_random_pool_with_nothing_selected_uses_every_visible_movie(movies):
    assert boxdlist.random_pool(movies, [], None, None) == movies

def test_random_pool_keeps_the_old_pool_after_a_pick(movies):
    # the pick selected only the winner, but the pool is still the old group
    pool = [movies[0], movies[2]]
    assert boxdlist.random_pool(movies, [movies[2]], pool, movies[2]) == pool

def test_random_pool_forgets_the_old_pool_if_the_user_chose_another_movie(movies):
    pool = [movies[0], movies[2]]
    # the user clicked another movie by hand
    assert boxdlist.random_pool(movies, [movies[1]], pool, movies[2]) == movies

def test_random_pool_drops_movies_that_are_no_longer_visible(movies):
    pool = [movies[0], movies[2]]
    # a filter hid Cidade de Deus
    result = boxdlist.random_pool(movies[:2], [movies[0]], pool, movies[0])
    assert result == [movies[0]]

def test_random_pool_falls_back_to_visible_if_the_pool_is_empty(movies):
    pool = [movies[0], movies[2]]
    visible = [movies[1]]   # none of the pool is shown anymore
    assert boxdlist.random_pool(visible, [movies[0]], pool, movies[0]) == visible

def test_random_pool_with_duplicates_uses_identity():
    first, second = movie("Same"), movie("Same")
    pool = [first, second]
    # the last pick was 'first', and only 'first' is selected
    assert boxdlist.random_pool(pool, [first], pool, first) == pool
    # 'second' is selected but the last pick was 'first': new choice, no pool
    assert boxdlist.random_pool([first, second], [second], pool, first) == [first, second]
    
# ---------- random pick among the selected movies ----------
def test_random_with_several_selected_picks_only_among_them(app, movies):
    app.set_movies(movies)
    for _ in range(50):
        app.table.selection_set("0", "2")   # Amélie and Cidade de Deus
        app.random_movie()
        assert app.last_randomized["name"] in ("Amélie", "Cidade de Deus")

def test_random_keeps_the_group_after_the_first_pick(app, movies):
    app.set_movies(movies)
    app.table.selection_set("0", "2")
    app.random_movie()   # now only the winner is selected
    for _ in range(50):
        app.random_movie()
        assert app.last_randomized["name"] in ("Amélie", "Cidade de Deus")

def test_random_with_one_selected_picks_among_all(app, movies, monkeypatch):
    monkeypatch.setattr(boxdlist.random, "choice", lambda seq: seq[-1])
    app.set_movies(movies)
    app.table.selection_set("0")
    app.random_movie()
    assert app.last_randomized["name"] == "No Year"   # the last of the whole list

def test_random_forgets_the_group_if_the_user_selects_another_movie(app, movies, monkeypatch):
    monkeypatch.setattr(boxdlist.random, "choice", lambda seq: seq[-1])
    app.set_movies(movies)
    app.table.selection_set("0", "2")
    app.random_movie()                 # Cidade de Deus
    app.table.selection_set("1")       # the user clicks Blade Runner by hand
    app.random_movie()
    assert app.last_randomized["name"] == "No Year"   # not in the old group

def test_random_group_is_forgotten_when_the_list_is_rebuilt(app, movies):
    app.set_movies(movies)
    app.table.selection_set("0", "2")
    app.random_movie()
    assert app.last_pool is not None
    app.update_list()   # same as typing in the search box
    assert app.last_pool is None

def test_random_with_everything_does_not_store_a_group(app, movies):
    app.set_movies(movies)
    app.random_movie()   # nothing selected
    assert app.last_pool is None

def test_set_movies_clears_the_random_group(app, movies):
    app.set_movies(movies)
    app.table.selection_set("0", "2")
    app.random_movie()
    app.set_movies(movies)   # like importing a new CSV
    assert app.last_pool is None
    
# ---------- rows of the random group in the table ----------
def pool_rows(app):
    # ids of the rows that have the pool tag
    return [r for r in app.table.get_children()
            if "pool" in app.table.item(r, "tags")]

def test_random_from_a_selection_colors_the_group_rows(app, movies):
    app.set_movies(movies)
    app.table.selection_set("0", "2")   # Amélie and Cidade de Deus
    app.random_movie()
    assert pool_rows(app) == ["0", "2"]

def test_random_from_everything_colors_no_rows(app, movies):
    app.set_movies(movies)
    app.random_movie()
    assert pool_rows(app) == []

def test_group_rows_keep_the_alternating_background(app, movies):
    app.set_movies(movies)
    app.table.selection_set("0", "2")
    app.random_movie()
    assert tuple(app.table.item("2", "tags")) == ("even", "pool")
    assert tuple(app.table.item("1", "tags")) == ("odd",)

def test_group_stays_colored_for_the_next_picks(app, movies):
    app.set_movies(movies)
    app.table.selection_set("0", "2")
    app.random_movie()
    app.random_movie()
    assert pool_rows(app) == ["0", "2"]

def test_group_stays_colored_when_only_the_winner_is_selected(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    app.table.selection_set("0", "2")
    app.random_movie()
    app.on_select()   # what Tk runs after the pick selected the winner
    assert pool_rows(app) == ["0", "2"]

def test_group_colors_go_away_when_the_user_selects_another_movie(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    app.table.selection_set("0", "2")
    app.random_movie()
    app.table.selection_set("1")   # Blade Runner, not in the group
    app.on_select()
    assert pool_rows(app) == []
    assert app.last_pool is None

def test_group_colors_go_away_when_the_selection_is_cleared(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    app.table.selection_set("0", "2")
    app.random_movie()
    app.clear_selection()
    app.on_select()
    assert pool_rows(app) == []

def test_group_colors_go_away_when_the_list_is_rebuilt(app, movies):
    app.set_movies(movies)
    app.table.selection_set("0", "2")
    app.random_movie()
    app.update_list()   # same as typing in the search box
    assert pool_rows(app) == []

def test_set_pool_none_removes_the_colors(app, movies):
    app.set_movies(movies)
    app.set_pool([movies[0]])
    assert pool_rows(app) == ["0"]
    app.set_pool(None)
    assert pool_rows(app) == []
    
# ---------- safe saving and backup ----------
def test_file_hash_changes_with_the_content(tmp_path):
    path = tmp_path / "w.csv"
    path.write_text("a", encoding="utf-8")
    first = boxdlist.file_hash(str(path))
    path.write_text("b", encoding="utf-8")
    assert boxdlist.file_hash(str(path)) != first

def test_file_hash_missing_file_returns_none(tmp_path):
    assert boxdlist.file_hash(str(tmp_path / "missing.csv")) is None

def test_backup_csv_copies_a_file_it_does_not_know(tmp_path):
    path = tmp_path / "w.csv"
    path.write_text("data", encoding="utf-8")
    backup_csv(str(path), None)
    assert (tmp_path / "w.csv.bak").read_text(encoding="utf-8") == "data"

def test_backup_csv_keeps_the_backup_when_the_file_is_ours(tmp_path):
    path = tmp_path / "w.csv"
    path.write_text("ours", encoding="utf-8")
    (tmp_path / "w.csv.bak").write_text("first", encoding="utf-8")
    backup_csv(str(path), boxdlist.file_hash(str(path)))
    assert (tmp_path / "w.csv.bak").read_text(encoding="utf-8") == "first"

def test_backup_csv_refreshes_when_the_file_changed_outside(tmp_path):
    path = tmp_path / "w.csv"
    path.write_text("fresh export", encoding="utf-8")
    (tmp_path / "w.csv.bak").write_text("old", encoding="utf-8")
    backup_csv(str(path), "hash-of-something-else")
    assert (tmp_path / "w.csv.bak").read_text(encoding="utf-8") == "fresh export"

def test_backup_csv_missing_file_does_nothing(tmp_path):
    backup_csv(str(tmp_path / "missing.csv"), None)   # must not raise
    assert not (tmp_path / "missing.csv.bak").exists()

def fake_config(monkeypatch):
    # a config that lives in a dict, so no real file is touched
    store = {}
    monkeypatch.setattr(boxdlist, "read_config", lambda: dict(store))
    monkeypatch.setattr(boxdlist, "write_config",
                        lambda data: (store.clear(), store.update(data)))
    return store

def test_second_delete_keeps_the_first_backup(app, movies, tmp_path, monkeypatch):
    path = tmp_path / "w.csv"
    save_movies(str(path), movies)
    fake_config(monkeypatch)
    monkeypatch.setattr(boxdlist, "read_last_path", lambda: str(path))
    confirm_delete(monkeypatch)
    app.set_movies(movies)
    app.table.selection_set("0")
    app.delete_selected()
    app.table.selection_set("0")
    app.delete_selected()
    # the backup still has the original 4 movies
    assert names(load_movies(str(tmp_path / "w.csv.bak"))[0]) == names(movies)

def test_new_export_over_the_same_path_renews_the_backup(app, movies, tmp_path, monkeypatch):
    path = tmp_path / "w.csv"
    save_movies(str(path), movies)
    fake_config(monkeypatch)
    monkeypatch.setattr(boxdlist, "read_last_path", lambda: str(path))
    confirm_delete(monkeypatch)
    app.set_movies(movies)
    app.table.selection_set("0")
    app.delete_selected()
    # a new export from Letterboxd replaces the file
    fresh = [movie("Fresh 1"), movie("Fresh 2"), movie("Fresh 3")]
    save_movies(str(path), fresh)
    app.set_movies(fresh)
    app.table.selection_set("0")
    app.delete_selected()
    assert names(load_movies(str(tmp_path / "w.csv.bak"))[0]) == names(fresh)
    
# ---------- workers ignore a closed window ----------
def window_is_gone_for(app, monkeypatch, error):
    def gone(*args, **kwargs):
        raise error("window closed")
    monkeypatch.setattr(app, "after", gone)

@pytest.mark.parametrize("error", [RuntimeError, tk.TclError])
def test_details_worker_ignores_a_closed_window(app, movies, monkeypatch, error):
    window_is_gone_for(app, monkeypatch, error)
    app._details_worker(movies[0])   # must not raise

@pytest.mark.parametrize("error", [RuntimeError, tk.TclError])
def test_check_worker_ignores_a_closed_window(app, monkeypatch, error):
    monkeypatch.setattr(boxdlist, "fetch_latest_release", lambda: {"tag_name": "v9.9.9"})
    window_is_gone_for(app, monkeypatch, error)
    app._check_worker()   # must not raise

@pytest.mark.parametrize("error", [RuntimeError, tk.TclError])
def test_download_worker_closed_window_deletes_the_installer(
        app, tmp_path, monkeypatch, error):
    target = tmp_path / "setup.exe"
    target.write_bytes(b"installer")
    monkeypatch.setattr(boxdlist, "download_file", lambda url, path: True)
    window_is_gone_for(app, monkeypatch, error)
    app._download_worker("https://x/setup.exe", target, file_hash(str(target)))   # must not raise
    assert not target.exists()

# ---------- no duplicate requests ----------
def test_select_marks_the_movie_as_on_its_way(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    assert boxdlist.movie_key(app.visible[0]) in app.details_inflight

def test_select_a_movie_already_on_its_way_starts_no_request(app, movies, monkeypatch):
    started = fake_threads(monkeypatch)
    app.set_movies(movies)
    app.details_inflight.add(boxdlist.movie_key(movies[0]))   # the prefetch asked first
    select_row(app, "0")
    assert started == []
    assert app.skeleton.winfo_manager() == "pack"   # still shows it is loading

def test_answer_takes_the_movie_off_the_waiting_list_after_select(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    app.set_movies(movies)
    select_row(app, "0")
    app._on_details_result(app.visible[0], DETAILS)
    assert boxdlist.movie_key(app.visible[0]) not in app.details_inflight

def test_answer_for_a_duplicate_copy_fills_the_panel(app, monkeypatch):
    # the prefetch asked for the first copy, the user selected the second
    fake_threads(monkeypatch)
    app.set_movies([movie("Same", "2000"), movie("Same", "2000")])
    select_row(app, "1")
    app._on_details_result(app.visible[0], DETAILS)
    assert panel_texts(app) == ("Same (2000)", "Comedy · 2h 02min", "A story.")
    
# ---------- the refresh keeps the list steady ----------
def filtered_app(app, movies):
    # Amélie (90 min) and Blade Runner (120 min) both pass a 130 minute limit
    app.set_movies(movies)
    details_for_ui(app, movies)
    app.runtime_max.set("130")
    app.update_list()   # also cancels the pending search timer

def test_refresh_does_not_rebuild_when_nothing_changed(app, movies, monkeypatch):
    filtered_app(app, movies)
    rebuilt = []
    monkeypatch.setattr(app, "update_list", lambda: rebuilt.append(1))
    app.refresh_filtered_list()
    assert rebuilt == []

def test_refresh_without_changes_still_updates_the_cells(app, movies):
    filtered_app(app, movies)
    assert app.table.set("0", "runtime") == "1h 30min"
    app.details_cache[boxdlist.movie_key(app.visible[0])]["runtime"] = 100
    app.refresh_filtered_list()
    assert app.table.set("0", "runtime") == "1h 40min"

def test_refresh_without_changes_keeps_the_selection(app, movies, monkeypatch):
    fake_threads(monkeypatch)
    filtered_app(app, movies)
    app.table.selection_set("1")
    app.refresh_filtered_list()
    assert app.table.selection() == ("1",)

def test_refresh_rebuilds_when_the_list_changed(app, movies, monkeypatch):
    filtered_app(app, movies)
    app.runtime_max.set("100")   # Blade Runner (120 min) no longer matches
    rebuilt = []
    original = app.update_list
    monkeypatch.setattr(app, "update_list",
                        lambda: (rebuilt.append(1), original()))
    app.refresh_filtered_list()
    assert rebuilt == [1]
    assert table_names(app) == ["Amélie"]

def test_refresh_rebuild_puts_the_scroll_back(app, movies, monkeypatch):
    filtered_app(app, movies)
    moved = []
    monkeypatch.setattr(app.table, "yview", lambda *args: (0.4, 0.6))
    monkeypatch.setattr(app.table, "yview_moveto", lambda fraction: moved.append(fraction))
    app.runtime_max.set("100")   # forces a rebuild
    app.refresh_filtered_list()
    assert moved == [0.4]

def test_refresh_without_changes_does_not_touch_the_scroll(app, movies, monkeypatch):
    filtered_app(app, movies)
    moved = []
    monkeypatch.setattr(app.table, "yview_moveto", lambda fraction: moved.append(fraction))
    app.refresh_filtered_list()
    assert moved == []

def test_build_visible_does_not_touch_the_table(app, movies):
    app.set_movies(movies)
    app.search.set("blade")
    before = table_names(app)
    result = app.build_visible()
    assert names(result) == ["Blade Runner"]
    assert table_names(app) == before   # the table only changes in update_list
    
# ---------- safe saving of the details cache ----------
def test_details_cache_save_leaves_no_temp_file(tmp_path, monkeypatch):
    path = cache_file(tmp_path, monkeypatch)
    boxdlist.write_details_cache({("A", "2000"): {"runtime": 90}})
    assert path.exists()
    assert not (tmp_path / "cache.json.tmp").exists()

def test_details_cache_failed_save_keeps_the_old_file(tmp_path, monkeypatch):
    cache_file(tmp_path, monkeypatch)
    boxdlist.write_details_cache({("Old", "1999"): {"runtime": 90}})
    def fail(source, target):
        raise OSError("disk full")
    monkeypatch.setattr(boxdlist.os, "replace", fail)
    boxdlist.write_details_cache({("New", "2000"): {"runtime": 100}})   # must be silent
    # the old data is still readable, and no temp file is left behind
    assert boxdlist.read_details_cache() == {("Old", "1999"): {"runtime": 90}}
    assert not (tmp_path / "cache.json.tmp").exists()

# ---------- the prefetch saves the cache now and then ----------
def capture_cache_saves(monkeypatch):
    # Fake write_details_cache that only records what it was asked to save
    saved = []
    monkeypatch.setattr(boxdlist, "write_details_cache",
                        lambda cache: saved.append(dict(cache)))
    return saved

def test_prefetch_saves_the_cache_every_few_answers(app, movies, monkeypatch):
    saved = capture_cache_saves(monkeypatch)
    monkeypatch.setattr(boxdlist, "DETAILS_SAVE_EVERY", 2)
    app.prefetch_total = 10   # more answers are still coming
    app.prefetch_done = 0
    for m in movies:   # 4 answers
        app._on_prefetch_result(m, DETAILS_WITH_ID)
    assert len(saved) == 2   # after the 2nd and after the 4th
    assert boxdlist.movie_key(movies[1]) in saved[0]   # the answer is saved before the count

def test_prefetch_saves_when_the_last_answer_arrives(app, movies, monkeypatch):
    saved = capture_cache_saves(monkeypatch)
    app.prefetch_total = 3
    app.prefetch_done = 0
    for m in movies[:3]:
        app._on_prefetch_result(m, DETAILS_WITH_ID)
    assert len(saved) == 1   # 50 is far away, so only the last answer saves

def test_prefetch_does_not_save_in_the_middle(app, movies, monkeypatch):
    saved = capture_cache_saves(monkeypatch)
    app.prefetch_total = 5
    app.prefetch_done = 0
    app._on_prefetch_result(movies[0], DETAILS_WITH_ID)
    assert saved == []

def test_prefetch_failed_answers_also_count_for_the_save(app, movies, monkeypatch):
    saved = capture_cache_saves(monkeypatch)
    monkeypatch.setattr(boxdlist, "DETAILS_SAVE_EVERY", 2)
    app.prefetch_total = 10
    app.prefetch_done = 0
    app._on_prefetch_result(movies[0], None)
    app._on_prefetch_result(movies[1], None)
    assert len(saved) == 1

# ---------- find_installer_hash ----------
HASH = "a" * 64

def setup_asset(digest):
    # a release with only the installer, with the given digest
    return {"assets": [{"name": "BoxdListSetup.exe",
                        "browser_download_url": "https://x/setup.exe",
                        "digest": digest}]}

def test_find_installer_hash_reads_the_digest():
    assert boxdlist.find_installer_hash(setup_asset("sha256:" + HASH)) == HASH

def test_find_installer_hash_gives_lowercase():
    assert boxdlist.find_installer_hash(setup_asset("SHA256:" + "A" * 64)) == HASH

@pytest.mark.parametrize("digest", [
    None,                        # old release, GitHub had no hash yet
    "",
    123,                         # not even text
    HASH,                        # missing the "sha256:" part
    "sha512:" + HASH,            # another kind of hash
    "sha256:" + "a" * 63,        # one character short
    "sha256:" + "g" * 64,        # "g" is not hex
])
def test_find_installer_hash_invalid_digest_returns_none(digest):
    assert boxdlist.find_installer_hash(setup_asset(digest)) is None

def test_find_installer_hash_ignores_other_files():
    release = {"assets": [{"name": "other.zip", "digest": "sha256:" + HASH}]}
    assert boxdlist.find_installer_hash(release) is None

def test_find_installer_hash_without_assets():
    assert boxdlist.find_installer_hash({}) is None

# ---------- verify_file ----------
def test_verify_file_keeps_a_matching_file(tmp_path):
    path = tmp_path / "setup.exe"
    path.write_bytes(b"installer")
    assert boxdlist.verify_file(path, file_hash(str(path))) is True
    assert path.exists()

def test_verify_file_deletes_a_file_that_does_not_match(tmp_path):
    path = tmp_path / "setup.exe"
    path.write_bytes(b"installer")
    assert boxdlist.verify_file(path, HASH) is False
    assert not path.exists()

def test_verify_file_without_a_hash_deletes_the_file(tmp_path):
    path = tmp_path / "setup.exe"
    path.write_bytes(b"installer")
    assert boxdlist.verify_file(path, None) is False
    assert not path.exists()

def test_verify_file_missing_file_returns_false(tmp_path):
    assert boxdlist.verify_file(tmp_path / "missing.exe", HASH) is False

# ---------- the update download is checked ----------
def capture_download(app, monkeypatch, content=b"installer", ok=True):
    # Fakes the download and captures what is handed to the main thread
    def fake(url, target):
        if ok:
            target.write_bytes(content)
        return ok
    monkeypatch.setattr(boxdlist, "download_file", fake)
    scheduled = []
    monkeypatch.setattr(app, "after",
                        lambda ms, func, *args: scheduled.append((func, args)))
    return scheduled

def test_download_worker_good_file_is_ok(app, tmp_path, monkeypatch):
    target = tmp_path / "setup.exe"
    scheduled = capture_download(app, monkeypatch)
    expected = hashlib.sha256(b"installer").hexdigest()
    app._download_worker("https://x/setup.exe", target, expected)
    assert scheduled == [(app._on_download_done, ("ok", target))]
    assert target.exists()

def test_download_worker_changed_file_is_deleted(app, tmp_path, monkeypatch):
    target = tmp_path / "setup.exe"
    scheduled = capture_download(app, monkeypatch)
    app._download_worker("https://x/setup.exe", target, HASH)   # wrong hash
    assert scheduled == [(app._on_download_done, ("invalid", target))]
    assert not target.exists()

def test_download_worker_failed_download(app, tmp_path, monkeypatch):
    target = tmp_path / "setup.exe"
    scheduled = capture_download(app, monkeypatch, ok=False)
    app._download_worker("https://x/setup.exe", target, HASH)
    assert scheduled == [(app._on_download_done, ("failed", target))]

def test_changed_file_shows_an_error_and_is_not_installed(app, tmp_path, monkeypatch):
    errors = []
    installed = []
    monkeypatch.setattr(boxdlist.messagebox, "showerror",
                        lambda *args, **kwargs: errors.append(args))
    monkeypatch.setattr(app, "install_update", lambda path: installed.append(path))
    app.downloading = True
    app._on_download_done("invalid", tmp_path / "setup.exe")
    assert installed == []
    assert errors[0][1] == "The update file is damaged or was changed. It was not installed."
    assert app.downloading is False   # the user can try again

def test_good_file_is_installed(app, tmp_path, monkeypatch):
    installed = []
    monkeypatch.setattr(app, "install_update", lambda path: installed.append(path))
    app._on_download_done("ok", tmp_path / "setup.exe")
    assert installed == [tmp_path / "setup.exe"]

def test_ask_update_without_a_hash_downloads_nothing(app, monkeypatch):
    started = fake_threads(monkeypatch)
    errors = []
    monkeypatch.setattr(boxdlist.messagebox, "askyesno", lambda *args, **kwargs: True)
    monkeypatch.setattr(boxdlist.messagebox, "showerror",
                        lambda *args, **kwargs: errors.append(args))
    app.update_url = "https://x/setup.exe"
    app.update_hash = None
    app.ask_update()
    assert started == []
    assert len(errors) == 1
    assert app.downloading is False

def test_ask_update_sends_the_hash_to_the_worker(app, monkeypatch):
    started = fake_threads(monkeypatch)
    monkeypatch.setattr(boxdlist.messagebox, "askyesno", lambda *args, **kwargs: True)
    app.update_url = "https://x/setup.exe"
    app.update_hash = HASH
    app.ask_update()
    assert started[0].target == app._download_worker
    assert started[0].args[2] == HASH
    
# ---------- genre menu ----------
def genre_menu_labels(app):
    # rebuilds the menu like Tk does when it opens, then reads every label
    app.update_genre_menu()
    last = app.genre_menu.index("end")
    if last is None:
        return []   # an empty menu has no last entry
    return [app.genre_menu.entrycget(i, "label") for i in range(last + 1)]

def test_genre_menu_lists_the_genres_sorted(app, movies):
    app.set_movies(movies)
    app.details_cache.update(genre_cache(movies))
    assert genre_menu_labels(app) == ["Comedy", "Crime", "Drama",
                                      "Romance", "Science Fiction"]

def test_genre_menu_without_details_shows_a_disabled_message(app, movies):
    app.set_movies(movies)
    assert genre_menu_labels(app) == ["No genres yet"]
    assert app.genre_menu.entrycget(0, "state") == "disabled"

def test_genre_menu_keeps_a_genre_that_was_checked(app, movies):
    app.set_movies(movies)
    app.details_cache.update(genre_cache(movies))
    app.update_genre_menu()
    var = app.genre_vars["Comedy"]
    var.set(True)
    app.update_genre_menu()   # the menu is rebuilt every time it opens
    assert app.genre_vars["Comedy"] is var   # same checkbox, not a new one
    assert app.genre_vars["Comedy"].get() is True

def test_genre_menu_only_lists_genres_of_the_current_list(app, movies):
    app.set_movies(movies)
    # a movie that is not in the list must not add its genre
    app.details_cache[("Deleted", "1999")] = {"genres": ["Horror"]}
    app.details_cache.update(genre_cache(movies))
    assert "Horror" not in genre_menu_labels(app)

# ---------- _on_update_result ----------
def new_release(tag="v99.0.0"):
    return {**setup_asset("sha256:" + HASH), "tag_name": tag}

def capture_ask_update(app, monkeypatch):
    asked = []
    monkeypatch.setattr(app, "ask_update", lambda: asked.append(1))
    app.update_version = None
    return asked

def test_update_result_without_a_release_does_nothing(app, monkeypatch):
    asked = capture_ask_update(app, monkeypatch)
    app._on_update_result(None)   # network error or invalid JSON
    assert asked == []
    assert app.update_version is None

def test_update_result_with_an_older_version_does_nothing(app, monkeypatch):
    asked = capture_ask_update(app, monkeypatch)
    app._on_update_result(new_release("v0.0.1"))
    assert asked == []
    assert app.update_version is None

def test_update_result_with_the_same_version_does_nothing(app, monkeypatch):
    asked = capture_ask_update(app, monkeypatch)
    app._on_update_result(new_release("v" + boxdlist.APP_VERSION))
    assert asked == []

def test_update_result_without_a_tag_does_nothing(app, monkeypatch):
    asked = capture_ask_update(app, monkeypatch)
    app._on_update_result({"assets": []})   # a release with no tag_name
    assert asked == []

def test_update_result_with_a_newer_version_saves_the_data_and_asks(app, monkeypatch):
    asked = capture_ask_update(app, monkeypatch)
    app._on_update_result(new_release("v99.0.0"))
    assert app.update_version == "99.0.0"   # the "v" is removed
    assert app.update_url == "https://x/setup.exe"
    assert app.update_hash == HASH
    assert asked == [1]

# ---------- ask_update ----------
def test_ask_update_answering_no_downloads_nothing(app, monkeypatch):
    started = fake_threads(monkeypatch)
    monkeypatch.setattr(boxdlist.messagebox, "askyesno", lambda *a, **k: False)
    app.update_version = "99.0.0"
    app.update_url = "https://x/setup.exe"
    app.update_hash = HASH
    app.ask_update()
    assert started == []
    assert app.downloading is False
    # the reminder stays on screen, so the user can click it later
    assert app.update_label.cget("text") == "Update pending"
    assert app.update_label.winfo_manager() == "pack"

def test_ask_update_answering_yes_starts_the_download(app, monkeypatch):
    started = fake_threads(monkeypatch)
    monkeypatch.setattr(boxdlist.messagebox, "askyesno", lambda *a, **k: True)
    app.update_version = "99.0.0"
    app.update_url = "https://x/setup.exe"
    app.update_hash = HASH
    app.ask_update()
    assert len(started) == 1
    assert app.downloading is True
    assert app.update_label.cget("text") == "Downloading update..."

def test_ask_update_without_a_link_shows_an_error(app, monkeypatch):
    started = fake_threads(monkeypatch)
    errors = []
    monkeypatch.setattr(boxdlist.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(boxdlist.messagebox, "showerror",
                        lambda *args, **kwargs: errors.append(args))
    app.update_version = "99.0.0"
    app.update_url = None
    app.update_hash = HASH
    app.ask_update()
    assert started == []
    assert errors[0][1] == "Could not find the installer link."
    assert app.update_label.cget("text") == "Update pending"

def test_ask_update_while_downloading_does_not_ask_again(app, monkeypatch):
    asked = []
    monkeypatch.setattr(boxdlist.messagebox, "askyesno",
                        lambda *a, **k: asked.append(1) or True)
    app.downloading = True
    app.ask_update()
    assert asked == []

def test_failed_download_shows_an_error_and_lets_the_user_try_again(app, tmp_path, monkeypatch):
    errors = []
    installed = []
    monkeypatch.setattr(boxdlist.messagebox, "showerror",
                        lambda *args, **kwargs: errors.append(args))
    monkeypatch.setattr(app, "install_update", lambda path: installed.append(path))
    app.downloading = True
    app._on_download_done("failed", tmp_path / "setup.exe")
    assert installed == []
    assert errors[0][1] == "Download failed."
    assert app.downloading is False
    assert app.update_label.cget("text") == "Update pending"