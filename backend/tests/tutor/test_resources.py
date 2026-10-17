from app.tutor.resources import ModelLinks, SearchLinks, SuggestedLink

LINK = SuggestedLink(
    title="P/E ratio explained",
    why="A clear primer.",
    search_query="site:investopedia.com P/E ratio",
    url="https://www.investopedia.com/terms/p/price-earningsratio.asp",
)


def test_search_links_are_built_from_the_query_and_ignore_any_url():
    link = SearchLinks().to_link(LINK)
    assert link.kind == "search"
    assert link.url == "https://duckduckgo.com/?q=site%3Ainvestopedia.com+P%2FE+ratio"


def test_model_links_use_the_url_when_it_is_a_plain_web_link():
    link = ModelLinks().to_link(LINK)
    assert (link.kind, link.url) == ("direct", LINK.url)


def test_model_links_fall_back_to_search_for_anything_else():
    for bad in ("", "javascript:alert(1)", "ftp://x.com/a", "not a url"):
        link = ModelLinks().to_link(LINK.model_copy(update={"url": bad}))
        assert link.kind == "search", bad
