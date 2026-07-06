import pytest
import json
import urllib.request
from urllib.error import HTTPError
from unittest.mock import patch, MagicMock
from backend.services.hindsight_client import HindsightClient

def test_hindsight_upload_document_suffixed():
    """Verify upload_document suffixes page document_ids and returns base filename"""
    client = HindsightClient(base_url="http://mock-hindsight", api_key="test_key")
    client.create_bank = MagicMock()
    
    resp = MagicMock()
    resp.__enter__.return_value = resp
    resp.read.return_value = json.dumps({"ids": ["mem_1", "mem_2"]}).encode("utf-8")
    
    with patch("urllib.request.urlopen") as mock_urlopen:
        mock_urlopen.return_value = resp
        
        result = client.upload_document(
            filename="doc_hash.md",
            content="Page 1 Content\n\n---\n\nPage 2 Content",
            vendor_name="vertiv"
        )
        
        assert result == "doc_hash.md"
        assert mock_urlopen.call_count == 1
        
        # Verify the payload request data
        req = mock_urlopen.call_args[0][0]
        payload = json.loads(req.data.decode("utf-8"))
        assert len(payload["items"]) == 2
        assert payload["items"][0]["document_id"] == "doc_hash.md_page_1"
        assert payload["items"][1]["document_id"] == "doc_hash.md_page_2"

def test_hindsight_delete_document_prefix():
    """Verify delete_document lists documents and deletes matching prefix page documents"""
    client = HindsightClient(base_url="http://mock-hindsight", api_key="test_key")
    
    # 1. Mock list_documents response
    resp_list = MagicMock()
    resp_list.__enter__.return_value = resp_list
    resp_list.read.return_value = json.dumps({
        "total": 3,
        "items": [
            {"id": "doc_hash.md_page_1"},
            {"id": "doc_hash.md_page_2"},
            {"id": "another_doc.md"}
        ]
    }).encode("utf-8")
    
    # 2. Mock delete responses
    resp_delete = MagicMock()
    resp_delete.__enter__.return_value = resp_delete
    resp_delete.status = 200
    
    with patch("urllib.request.urlopen") as mock_urlopen:
        mock_urlopen.side_effect = [resp_list, resp_delete, resp_delete]
        
        client.delete_document("doc_hash.md", "vertiv")
        
        # urlopen should be called 3 times: 1 to list, 2 to delete doc_hash.md_page_1 and doc_hash.md_page_2
        assert mock_urlopen.call_count == 3
        
        # Verify URL calls
        args_list = [call[0][0].full_url for call in mock_urlopen.call_args_list]
        assert "http://mock-hindsight/v1/default/banks/vertiv/documents" in args_list[0]
        assert "http://mock-hindsight/v1/default/banks/vertiv/documents/doc_hash.md_page_1" in args_list[1]
        assert "http://mock-hindsight/v1/default/banks/vertiv/documents/doc_hash.md_page_2" in args_list[2]

def test_hindsight_get_document_page_merging():
    """Verify get_document falls back to merging page documents on 404"""
    client = HindsightClient(base_url="http://mock-hindsight", api_key="test_key")
    client.create_bank = MagicMock()
    
    # 1. Mock initial GET -> returns 404
    err_404 = HTTPError("http://mock-hindsight/v1/default/banks/default/documents/doc_hash.md", 404, "Not Found", {}, None)
    
    # 2. Mock list_documents response
    resp_list = MagicMock()
    resp_list.__enter__.return_value = resp_list
    resp_list.read.return_value = json.dumps({
        "total": 2,
        "items": [
            {"id": "doc_hash.md_page_2"},
            {"id": "doc_hash.md_page_1"}
        ]
    }).encode("utf-8")
    
    # 3. Mock page 1 and page 2 GET detail responses
    resp_page1 = MagicMock()
    resp_page1.__enter__.return_value = resp_page1
    resp_page1.read.return_value = json.dumps({
        "id": "doc_hash.md_page_1",
        "original_text": "Page 1 Content",
        "memory_unit_count": 5,
        "created_at": "2026-07-06T12:00:00Z"
    }).encode("utf-8")
    
    resp_page2 = MagicMock()
    resp_page2.__enter__.return_value = resp_page2
    resp_page2.read.return_value = json.dumps({
        "id": "doc_hash.md_page_2",
        "original_text": "Page 2 Content",
        "memory_unit_count": 3,
        "created_at": "2026-07-06T12:00:00Z"
    }).encode("utf-8")
    
    with patch("urllib.request.urlopen") as mock_urlopen:
        mock_urlopen.side_effect = [err_404, resp_list, resp_page1, resp_page2]
        
        result = client.get_document("doc_hash.md", "default")
        
        assert result["id"] == "doc_hash.md"
        assert result["original_text"] == "Page 1 Content\n\n---\n\nPage 2 Content"
        assert result["memory_unit_count"] == 8
        assert "content_hash" in result
        
        # Verify URL calls
        args_list = [call[0][0].full_url for call in mock_urlopen.call_args_list]
        assert "documents/doc_hash.md" in args_list[0]
        assert "banks/default/documents" in args_list[1]
        assert "documents/doc_hash.md_page_1" in args_list[2]
        assert "documents/doc_hash.md_page_2" in args_list[3]
