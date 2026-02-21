"""
Test script to verify price formatting preservation.
"""
import tempfile
import os
from openpyxl import Workbook
from excel_handler import ExcelHandler

def test_price_formatting():
    # Create test workbook with formatted prices
    wb = Workbook()
    ws = wb.active

    # Add headers
    headers = ['PAGE', 'PRODUCT NAME', 'BARCODE', 'CUTTING PRICE', 'OFFER PRICE']
    ws.append(headers)

    # Add test data with prices that have .00
    ws.append([1, 'Test Product 1', '123456', 10.0, 8.0])
    ws['D2'].number_format = '0.00'  # Format cutting price
    ws['E2'].number_format = '0.00'  # Format offer price

    ws.append([1, 'Test Product 2', '789012', 15.5, 12.99])
    ws['D3'].number_format = '0.00'
    ws['E3'].number_format = '0.00'

    ws.append([2, 'Test Product 3', '', 20.0, 18.0])
    ws['D4'].number_format = '0.00'
    ws['E4'].number_format = '0.00'

    # Save to temp file
    temp_file = os.path.join(tempfile.gettempdir(), 'test_prices.xlsx')
    wb.save(temp_file)
    print(f'Test Excel file created: {temp_file}')

    # Test reading with ExcelHandler
    handler = ExcelHandler(temp_file)
    handler.load()
    products = handler.read_products()
    print('\nProducts read from Excel:')
    for p in products:
        print(f'  {p["product_name"]}: cutting={p["cutting_price"]}, offer={p["offer_price"]}')

    handler.close()
    os.remove(temp_file)
    
    # Verify prices are preserved with .00
    expected_results = [
        ('Test Product 1', '10.00', '8.00'),
        ('Test Product 2', '15.50', '12.99'),
        ('Test Product 3', '20.00', '18.00')
    ]
    
    print('\nVerification:')
    all_passed = True
    for i, (name, expected_cutting, expected_offer) in enumerate(expected_results):
        actual_cutting = products[i]['cutting_price']
        actual_offer = products[i]['offer_price']
        
        cutting_ok = actual_cutting == expected_cutting
        offer_ok = actual_offer == expected_offer
        
        print(f'  {name}: cutting={actual_cutting} ({expected_cutting}) {"✓" if cutting_ok else "✗"}, offer={actual_offer} ({expected_offer}) {"✓" if offer_ok else "✗"}')
        
        if not (cutting_ok and offer_ok):
            all_passed = False
    
    print(f'\nOverall result: {"✓ PASSED" if all_passed else "✗ FAILED"}')
    return all_passed

if __name__ == '__main__':
    test_price_formatting()