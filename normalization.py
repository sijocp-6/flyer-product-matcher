"""
Normalization utilities for text and barcode processing.
Implements exact normalization rules as specified.
"""
import re
import logging

logger = logging.getLogger(__name__)

# Symbols to replace with space
SYMBOLS_TO_REPLACE = [
    '"', "'", '"', '"', '*', '®', '™', '/', '\\',
    '(', ')', '[', ']', '{', '}', ':', ';', ',',
    '+', '@', '%', '#', '!', '?', '|', '&', '.',
    '-', '$', '_'
]


def normalize_text(text):
    """  
    Normalize text for matching.
    
    Rules:
    1. Replace symbols with space: " ' " " * ® ™ / \\ ( ) [ ] { } : ; , + @ % # ! ? | & . - $ _
    2. Collapse spaces
    3. Lowercase
    4. Keep internal spaces
    
    Args:
        text: Input text string
        
    Returns:
        Normalized string
    """
    if not text:
        return ""
    
    # Convert to string and strip
    text = str(text).strip()
    
    # Replace all symbols with space
    for symbol in SYMBOLS_TO_REPLACE:
        text = text.replace(symbol, ' ')
    
    # Collapse multiple spaces into one
    text = ' '.join(text.split())
    
    # Lowercase
    text = text.lower()
    
    logger.debug(f"Normalized text: '{text}'")
    return text


def normalize_barcode(barcode):
    """
    Normalize barcode to digits-only string.
    
    Critical rules:
    - Never allow float conversion
    - Fix scientific notation
    - Strip trailing .0
    - Return digits-only or empty string
    
    Args:
        barcode: Input barcode (can be string, int, float, or None)
        
    Returns:
        Digits-only string or empty string
    """
    if barcode is None or barcode == "":
        return ""
    
    # Convert to string first to handle all types
    barcode_str = str(barcode).strip()
    
    # Handle empty or whitespace
    if not barcode_str:
        return ""
    
    # Remove any .0 suffix (from Excel float conversion)
    if barcode_str.endswith('.0'):
        barcode_str = barcode_str[:-2]
    
    # Extract only digits
    digits_only = ''.join(c for c in barcode_str if c.isdigit())
    
    logger.debug(f"Normalized barcode: '{barcode}' -> '{digits_only}'")
    return digits_only


def get_barcode_variants(barcode):
    """
    Generate leading-zero variants of a barcode.
    
    Examples:
        "123" -> ["123", "0123", "00123"]
        "0456" -> ["456", "0456", "00456"]
    
    Args:
        barcode: Normalized barcode string (digits-only)
        
    Returns:
        List of barcode variants
    """
    if not barcode:
        return []
    
    # Remove leading zeros to get base
    base = barcode.lstrip('0') or '0'
    
    # Generate variants with 0, 1, 2 leading zeros
    variants = []
    
    # No leading zeros
    variants.append(base)
    
    # One leading zero
    if base != '0':
        variants.append('0' + base)
    
    # Two leading zeros
    if base != '0':
        variants.append('00' + base)
    
    # Original if different from base
    if barcode not in variants:
        variants.append(barcode)
    
    logger.debug(f"Barcode variants for '{barcode}': {variants}")
    return variants


def make_safe_filename(text):
    """
    Create a safe filename from text.
    
    Args:
        text: Input text
        
    Returns:
        Safe filename string
    """
    if not text:
        return "unnamed"
    
    # Remove/replace unsafe characters
    safe = str(text).strip()
    
    # Replace problematic characters
    unsafe_chars = ['<', '>', ':', '"', '/', '\\', '|', '?', '*']
    for char in unsafe_chars:
        safe = safe.replace(char, '_')
    
    # Collapse underscores and spaces
    safe = '_'.join(safe.split())
    
    # Limit length
    if len(safe) > 200:
        safe = safe[:200]
    
    return safe or "unnamed"
