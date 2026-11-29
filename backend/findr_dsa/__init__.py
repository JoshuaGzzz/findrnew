"""FINDr DSA engine: searching algorithms, data structures, text matching, and the search engine built from them."""
from .engine import SearchEngine
from .searching import (ALGORITHMS, SearchResult, binary_search, binary_search_recursive, jump_search, linear_search,
                        lower_bound, range_search_binary, range_search_linear, upper_bound)
from .sorting import insertion_sort, is_sorted, merge_sort
from .structures import HashTable, LinkedList, MinHeap, Queue, Stack, Trie
from .text import (MATCH_STOPWORDS, SYN_GROUPS, canon, claim_match, clean_tokens, levenshtein, normalize, stem,
                   tokenize, with_synonyms, word_similarity)

__all__ = [
    "SearchEngine", "ALGORITHMS", "SearchResult", "binary_search", "binary_search_recursive", "jump_search",
    "linear_search", "lower_bound", "upper_bound", "range_search_binary", "range_search_linear", "merge_sort",
    "insertion_sort", "is_sorted", "HashTable", "LinkedList", "MinHeap", "Queue", "Stack", "Trie",
    "SYN_GROUPS", "MATCH_STOPWORDS", "normalize", "tokenize", "clean_tokens", "stem", "canon", "with_synonyms",
    "levenshtein", "word_similarity", "claim_match",
]
