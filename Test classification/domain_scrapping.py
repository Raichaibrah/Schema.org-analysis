import argparse
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import urljoin, urlparse

import pandas as pd
import requests
from bs4 import BeautifulSoup
from tqdm import tqdm


PAGE_KEYWORDS = [
    "about", "a-propos", "qui-sommes-nous",
    "our-story", "notre-histoire",
    "mission", "missions",
    "activity", "activities", "activites",
    "activités", "services",
    "what-we-do", "que-faisons-nous",
    "organisation", "organization",
    "presentation", "présentation",
    "our-work", "notre-action"
]


def normalize_url(domain: str) -> str:
    domain = str(domain).strip()
    if not domain.startswith(("http://", "https://")):
        domain = "https://" + domain
    return domain.rstrip("/") + "/"


def same_domain(url1: str, url2: str) -> bool:
    host1 = (urlparse(url1).hostname or "").lower().removeprefix("www.")
    host2 = (urlparse(url2).hostname or "").lower().removeprefix("www.")
    return host1 == host2


def fetch_page(url: str, timeout: float, headers: Dict[str, str]):
    try:
        response = requests.get(
            url,
            headers=headers,
            timeout=timeout,
            allow_redirects=True
        )
        response.raise_for_status()

        content_type = response.headers.get("Content-Type", "").lower()
        if "text/html" not in content_type:
            return None

        return response
    except requests.RequestException:
        return None


def extract_content(
    url: str,
    max_chars_per_page: int,
    timeout: float,
    headers: Dict[str, str]
) -> Optional[Dict[str, str]]:
    response = fetch_page(url, timeout, headers)
    if response is None:
        return None

    response.encoding = response.apparent_encoding
    soup = BeautifulSoup(response.text, "html.parser")

    for element in soup([
        "script", "style", "noscript", "svg", "iframe",
        "nav", "footer", "header", "form"
    ]):
        element.decompose()

    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    meta = soup.find(
        "meta",
        attrs={"name": re.compile("description", re.I)}
    )
    description = meta.get("content", "") if meta else ""

    headings = [
        tag.get_text(" ", strip=True)
        for tag in soup.find_all(["h1", "h2", "h3"])
        if tag.get_text(" ", strip=True)
    ]

    main = soup.find("main") or soup.find("article") or soup.body or soup
    text = re.sub(r"\s+", " ", main.get_text(" ", strip=True))

    return {
        "url": response.url,
        "title": title,
        "description": description,
        "headings": " | ".join(headings),
        "content": text[:max_chars_per_page]
    }


def discover_pages(
    homepage_url: str,
    max_pages_per_domain: int,
    timeout: float,
    headers: Dict[str, str]
) -> List[str]:
    if max_pages_per_domain <= 1:
        return []

    response = fetch_page(homepage_url, timeout, headers)
    if response is None:
        return []

    soup = BeautifulSoup(response.text, "html.parser")
    candidates = []

    for link in soup.find_all("a", href=True):
        href = link["href"].strip()
        if href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue

        absolute_url = urljoin(response.url, href)
        if not same_domain(response.url, absolute_url):
            continue

        anchor_text = link.get_text(" ", strip=True).lower()
        url_text = absolute_url.lower()
        relevance = sum(
            keyword in anchor_text or keyword in url_text
            for keyword in PAGE_KEYWORDS
        )
        if relevance:
            candidates.append((relevance, absolute_url))

    candidates.sort(key=lambda item: item[0], reverse=True)

    selected = []
    seen = {response.url.rstrip("/")}
    for _, url in candidates:
        normalized = url.rstrip("/")
        if normalized not in seen:
            selected.append(url)
            seen.add(normalized)
        if len(selected) >= max_pages_per_domain - 1:
            break

    return selected


def scrape_domain(
    domain: str,
    max_pages_per_domain: int,
    max_chars_per_page: int,
    timeout: float,
    delay: float,
    headers: Dict[str, str]
) -> Dict[str, object]:
    homepage = normalize_url(domain)
    result = {
        "domain": domain,
        "status": "success",
        "pages_scraped": 0,
        "pages": []
    }

    try:
        home_data = extract_content(
            homepage, max_chars_per_page, timeout, headers
        )
        if home_data is None:
            result["status"] = "unreachable"
            return result

        result["pages"].append(home_data)
        discovered = discover_pages(
            home_data["url"], max_pages_per_domain, timeout, headers
        )

        for url in discovered:
            if delay:
                time.sleep(delay)
            page_data = extract_content(
                url, max_chars_per_page, timeout, headers
            )
            if page_data:
                result["pages"].append(page_data)

        result["pages_scraped"] = len(result["pages"])
    except Exception as error:
        result["status"] = f"error: {str(error)[:150]}"

    return result


def positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("La valeur doit être supérieure à zéro.")
    return number


def positive_float(value: str) -> float:
    number = float(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("La valeur doit être supérieure à zéro.")
    return number


def non_negative_float(value: str) -> float:
    number = float(value)
    if number < 0:
        raise argparse.ArgumentTypeError("La valeur ne peut pas être négative.")
    return number


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Scrape la page d'accueil et quelques pages internes de domaines."
    )
    parser.add_argument(
        "--input", required=True, type=Path,
        help="Fichier d'entrée (CSV/TSV)."
    )
    parser.add_argument(
        "--output", type=Path,
        help="CSV agrégé par domaine (défaut : <entrée>_scraped_domains.csv)."
    )
    parser.add_argument(
        "--pages-output", type=Path,
        help="CSV détaillé par page (défaut : <entrée>_scraped_pages.csv)."
    )
    parser.add_argument(
        "--delimiter", default=r"\t",
        help=r"Séparateur du fichier d'entrée (défaut : \t)."
    )
    parser.add_argument(
        "--has-header", action="store_true",
        help="Indique que la première ligne contient des noms de colonnes."
    )
    parser.add_argument(
        "--domain-column", default="pld",
        help="Nom de la colonne de domaine si --has-header est activé (défaut : pld)."
    )
    parser.add_argument("--max-pages", type=positive_int, default=4)
    parser.add_argument("--max-chars", type=positive_int, default=3000)
    parser.add_argument("--workers", type=positive_int, default=3)
    parser.add_argument("--timeout", type=positive_float, default=15)
    parser.add_argument("--delay", type=non_negative_float, default=0.5)
    parser.add_argument(
        "--user-agent", default="TaxonomyResearchBot/1.0 (academic research)",
        help="User-Agent transmis aux sites."
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    delimiter = "\t" if args.delimiter == r"\t" else args.delimiter

    input_file = args.input.expanduser().resolve()
    output_file = args.output or input_file.with_name(
        input_file.stem + "_scraped_domains.csv"
    )
    pages_file = args.pages_output or input_file.with_name(
        input_file.stem + "_scraped_pages.csv"
    )

    df = pd.read_csv(
        input_file,
        sep=delimiter,
        encoding="utf-8-sig",
        header=0 if args.has_header else None
    )

    if args.has_header:
        if args.domain_column not in df.columns:
            raise ValueError(
                f"Colonne de domaine introuvable : {args.domain_column!r}. "
                f"Colonnes disponibles : {df.columns.tolist()}"
            )
        domain_values = df[args.domain_column]
    else:
        if df.empty or len(df.columns) == 0:
            raise ValueError("Le fichier d'entrée ne contient aucune colonne de domaines.")
        domain_values = df.iloc[:, 0]

    domains = (
        domain_values.dropna().astype(str).str.strip()
        .loc[lambda values: values != ""]
        .drop_duplicates().tolist()
    )

    if not domains:
        raise ValueError("Aucun domaine exploitable n'a été trouvé dans le fichier.")

    print(f"Domaines à scraper : {len(domains)}")

    headers = {"User-Agent": args.user_agent}
    domain_results = []
    page_results = []

    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures = {
            executor.submit(
                scrape_domain,
                domain,
                args.max_pages,
                args.max_chars,
                args.timeout,
                args.delay,
                headers
            ): domain
            for domain in domains
        }

        for future in tqdm(
            as_completed(futures),
            total=len(futures),
            desc="Scraping"
        ):
            result = future.result()
            pages = result.pop("pages")

            result["titles"] = " | ".join(page["title"] for page in pages)
            result["descriptions"] = " | ".join(
                page["description"] for page in pages
            )
            result["headings"] = " | ".join(
                page["headings"] for page in pages
            )
            result["content"] = "\n\n".join(
                f"URL: {page['url']}\n"
                f"TITLE: {page['title']}\n"
                f"DESCRIPTION: {page['description']}\n"
                f"HEADINGS: {page['headings']}\n"
                f"CONTENT: {page['content']}"
                for page in pages
            )
            domain_results.append(result)

            page_results.extend(
                {"domain": result["domain"], **page}
                for page in pages
            )

    output_file.parent.mkdir(parents=True, exist_ok=True)
    pages_file.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(domain_results).to_csv(
        output_file, index=False, encoding="utf-8-sig"
    )
    pd.DataFrame(page_results).to_csv(
        pages_file, index=False, encoding="utf-8-sig"
    )

    print("\nScraping terminé.")
    print(f"Résultats par domaine : {output_file}")
    print(f"Résultats par page : {pages_file}")
    print(pd.Series([result["status"] for result in domain_results]).value_counts())


if __name__ == "__main__":
    main()
