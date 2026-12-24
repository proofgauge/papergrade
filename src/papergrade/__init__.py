"""papergrade: archival paper, newsprint, microfiche and vintage print-plate aging compositor."""

from papergrade.engine import STOCKS, GradeOptions, Stock, get_stock, grade, list_stocks

__version__ = "1.0.0"
__all__ = ["STOCKS", "GradeOptions", "Stock", "get_stock", "grade", "list_stocks", "__version__"]
