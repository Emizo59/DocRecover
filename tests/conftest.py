"""Shared pytest fixtures: synthetic real Office/PDF files and NTFS/FAT32/exFAT/RecycleBin images."""

from __future__ import annotations

import io
import struct
import zipfile
from pathlib import Path

import openpyxl
import pytest
from pypdf import PdfWriter


def make_valid_docx(title: str = "Quarterly Report", body: str = "Revenue grew 24% in Q4.") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            "</Types>",
        )
        zf.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="word/document.xml"/></Relationships>',
        )
        zf.writestr(
            "word/document.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body>"
            f"<w:p><w:pPr><w:pStyle w:val=\"Heading1\"/></w:pPr><w:r><w:t>{title}</w:t></w:r></w:p>"
            f"<w:p><w:r><w:t>{body}</w:t></w:r></w:p>"
            "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Item</w:t></w:r></w:p></w:tc>"
            "<w:tc><w:p><w:r><w:t>Total</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
            "</w:body></w:document>",
        )
    return buf.getvalue()


def make_valid_xlsx() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Budget"
    ws.append(["Department", "Q1", "Q2"])
    ws.append(["Engineering", 12000, 14500])
    ws.append(["Marketing", 8000, 9200])
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def make_valid_pptx(slide_text: str = "Annual Strategy Deck") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Override PartName="/ppt/presentation.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
            "</Types>",
        )
        zf.writestr(
            "ppt/presentation.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
            "<p:sldIdLst/></p:presentation>",
        )
        zf.writestr(
            "ppt/slides/slide1.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            f"<p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>{slide_text}</a:t></a:r></a:p>"
            "</p:txBody></p:sp></p:spTree></p:cSld></p:sld>",
        )
    return buf.getvalue()


def make_valid_pdf(num_pages: int = 2) -> bytes:
    writer = PdfWriter()
    for _ in range(num_pages):
        writer.add_blank_page(width=612, height=792)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def make_valid_ole2_doc() -> bytes:
    """Build a minimal valid OLE2/CFB binary with Root Entry + WordDocument stream."""
    sector_size = 512
    header = bytearray(512)
    header[0:8] = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"
    struct.pack_into("<H", header, 0x18, 0x003E)
    struct.pack_into("<H", header, 0x1A, 0x0003)
    struct.pack_into("<H", header, 0x1C, 0xFFFE)
    struct.pack_into("<H", header, 0x1E, 9)  # 512 bytes
    struct.pack_into("<H", header, 0x20, 6)
    struct.pack_into("<I", header, 0x2C, 1)  # 1 FAT sector
    struct.pack_into("<I", header, 0x30, 1)  # Directory at sector 1
    struct.pack_into("<I", header, 0x38, 0x1000)
    struct.pack_into("<I", header, 0x3C, 0xFFFFFFFE)
    struct.pack_into("<I", header, 0x44, 0xFFFFFFFE)
    # DIFAT[0] = sector 0 (FAT sector), rest FREESECT
    struct.pack_into("<I", header, 0x4C, 0)
    for i in range(1, 109):
        struct.pack_into("<I", header, 0x4C + i * 4, 0xFFFFFFFF)

    # Sector 0: FAT
    fat = bytearray(sector_size)
    fat_entries = [0xFFFFFFFF] * 128
    fat_entries[0] = 0xFFFFFFFD  # FATSECT
    fat_entries[1] = 0xFFFFFFFE  # ENDOFCHAIN (Directory)
    fat_entries[2] = 0xFFFFFFFE  # ENDOFCHAIN (WordDocument)
    struct.pack_into("<128I", fat, 0, *fat_entries)

    # Sector 1: Directory (Root Entry + WordDocument)
    dir_sec = bytearray(sector_size)
    # Entry 0: Root Entry
    root_name = "Root Entry\x00".encode("utf-16-le")
    dir_sec[0 : len(root_name)] = root_name
    struct.pack_into("<H", dir_sec, 64, len(root_name))
    dir_sec[66] = 5  # Root Storage

    # Entry 1: WordDocument
    wd_name = "WordDocument\x00".encode("utf-16-le")
    base = 128
    dir_sec[base : base + len(wd_name)] = wd_name
    struct.pack_into("<H", dir_sec, base + 64, len(wd_name))
    dir_sec[base + 66] = 2  # Stream
    struct.pack_into("<I", dir_sec, base + 116, 2)  # Start sector 2
    struct.pack_into("<I", dir_sec, base + 120, 512)  # Size 512

    # Sector 2: WordDocument stream with FIB magic & readable text
    wd_sec = bytearray(sector_size)
    struct.pack_into("<H", wd_sec, 0, 0xA5EC)
    msg = "Confidential Legacy Word Proposal".encode("utf-16-le")
    wd_sec[32 : 32 + len(msg)] = msg

    return bytes(header + fat + dir_sec + wd_sec)


def _build_mft_record(
    flags: int,
    name: str,
    parent_ref: int,
    is_resident: bool = True,
    resident_data: bytes = b"",
    data_lcn: int = 0,
    data_clusters: int = 0,
    real_size: int = 0,
) -> bytes:
    """Build a valid 1024-byte NTFS MFT record with USA fixup, $FILE_NAME, and optional $DATA."""
    rec = bytearray(1024)
    rec[0:4] = b"FILE"
    struct.pack_into("<HH", rec, 4, 48, 3)  # USA at 48, count=3 (USN + 2 sectors)
    struct.pack_into("<H", rec, 20, 56)  # First attribute offset
    struct.pack_into("<H", rec, 22, flags)

    pos = 56
    # $FILE_NAME (0x30)
    utf16 = name.encode("utf-16-le")
    fn_content = bytearray(66 + len(utf16))
    struct.pack_into("<Q", fn_content, 0, parent_ref)
    fn_content[64] = len(name)
    fn_content[65] = 3  # Win32 + DOS
    fn_content[66:] = utf16

    fn_attr_len = (24 + len(fn_content) + 7) & ~7
    struct.pack_into("<IIBBHHH", rec, pos, 0x30, fn_attr_len, 0, 0, 0, 0, 0)
    struct.pack_into("<IH", rec, pos + 16, len(fn_content), 24)
    rec[pos + 24 : pos + 24 + len(fn_content)] = fn_content
    pos += fn_attr_len

    # $DATA (0x80)
    if is_resident and resident_data:
        d_len = (24 + len(resident_data) + 7) & ~7
        struct.pack_into("<IIBBHHH", rec, pos, 0x80, d_len, 0, 0, 0, 0, 0)
        struct.pack_into("<IH", rec, pos + 16, len(resident_data), 24)
        rec[pos + 24 : pos + 24 + len(resident_data)] = resident_data
        pos += d_len
    elif not is_resident and data_clusters > 0:
        # Encode single NTFS data run (length, offset)
        len_bytes = data_clusters.to_bytes(2, "little", signed=False)
        off_bytes = data_lcn.to_bytes(2, "little", signed=True)
        runlist = bytes([(len(off_bytes) << 4) | len(len_bytes)]) + len_bytes + off_bytes + b"\x00"
        d_len = (64 + len(runlist) + 7) & ~7
        struct.pack_into("<IIBBHHH", rec, pos, 0x80, d_len, 1, 0, 0, 0, 0)
        struct.pack_into("<H", rec, pos + 32, 64)  # run offset
        struct.pack_into("<Q", rec, pos + 40, data_clusters * 4096)  # alloc size
        struct.pack_into("<Q", rec, pos + 48, real_size)  # real size
        rec[pos + 64 : pos + 64 + len(runlist)] = runlist
        pos += d_len

    struct.pack_into("<I", rec, pos, 0xFFFFFFFF)

    # Apply USA stamps at sector ends 510..512 and 1022..1024
    usn = b"\x01\x00"
    rec[48:50] = usn
    rec[50:52] = rec[510:512]
    rec[52:54] = rec[1022:1024]
    rec[510:512] = usn
    rec[1022:1024] = usn
    return bytes(rec)


def build_synthetic_ntfs_image(path: Path) -> Path:
    """Create a realistic 256 KB synthetic NTFS disk image containing deleted Word, Excel, PDF & invalid PPTX."""
    cluster_size = 4096
    num_clusters = 64
    img = bytearray(cluster_size * num_clusters)

    # Boot sector (cluster 0)
    img[3:11] = b"NTFS    "
    struct.pack_into("<H", img, 0x0B, 512)  # bytes per sector
    img[0x0D] = 8  # sectors per cluster (4096 bytes)
    struct.pack_into("<Q", img, 0x28, (cluster_size * num_clusters) // 512)
    struct.pack_into("<Q", img, 0x30, 4)  # $MFT starts at LCN 4
    struct.pack_into("<b", img, 0x40, -10)  # 2^10 = 1024 byte MFT records

    # Payloads placed in clusters 10+
    docx_bytes = make_valid_docx("Project Alpha Proposal", "This deleted Word document was fully recovered.")
    pdf_bytes = make_valid_pdf(2)
    xlsx_bytes = make_valid_xlsx()
    # Partial docx (truncated ZIP missing central directory)
    partial_docx = docx_bytes[: max(120, len(docx_bytes) // 2)]
    # Invalid overwritten pptx (random non-ZIP garbage)
    invalid_pptx = b"\xDE\xAD\xBE\xEF" * 1024

    def write_clusters(lcn: int, payload: bytes) -> int:
        clusters_needed = max(1, (len(payload) + cluster_size - 1) // cluster_size)
        start = lcn * cluster_size
        img[start : start + len(payload)] = payload
        return clusters_needed

    c_docx = write_clusters(10, docx_bytes)
    c_pdf = write_clusters(16, pdf_bytes)
    c_xlsx = write_clusters(22, xlsx_bytes)
    c_partial = write_clusters(28, partial_docx)
    c_invalid = write_clusters(34, invalid_pptx)

    # Build MFT starting at LCN 4 (4 clusters = 16 records of 1024 bytes)
    mft_base = 4 * cluster_size

    def put_mft(idx: int, rec: bytes) -> None:
        off = mft_base + idx * 1024
        img[off : off + 1024] = rec

    # Record 0: $MFT itself (4 clusters at LCN 4)
    put_mft(0, _build_mft_record(flags=1, name="$MFT", parent_ref=5, is_resident=False, data_lcn=4, data_clusters=4, real_size=16 * 1024))
    # Record 5: Root directory '.'
    put_mft(5, _build_mft_record(flags=3, name=".", parent_ref=5))
    # Record 6: Active directory 'Users' under root
    put_mft(6, _build_mft_record(flags=3, name="Users", parent_ref=5))
    # Record 7: Active directory 'Documents' under Users
    put_mft(7, _build_mft_record(flags=3, name="Documents", parent_ref=6))

    # Record 8: Deleted valid Word doc
    put_mft(8, _build_mft_record(flags=0, name="Proposal_2026.docx", parent_ref=7, is_resident=False, data_lcn=10, data_clusters=c_docx, real_size=len(docx_bytes)))
    # Record 9: Deleted valid PDF
    put_mft(9, _build_mft_record(flags=0, name="Invoice_March.pdf", parent_ref=7, is_resident=False, data_lcn=16, data_clusters=c_pdf, real_size=len(pdf_bytes)))
    # Record 10: Deleted valid Excel workbook
    put_mft(10, _build_mft_record(flags=0, name="Budget_2026.xlsx", parent_ref=7, is_resident=False, data_lcn=22, data_clusters=c_xlsx, real_size=len(xlsx_bytes)))
    # Record 11: Deleted partially overwritten Word doc
    put_mft(11, _build_mft_record(flags=0, name="Draft_Notes.docx", parent_ref=7, is_resident=False, data_lcn=28, data_clusters=c_partial, real_size=len(partial_docx)))
    # Record 12: Deleted overwritten invalid PowerPoint
    put_mft(12, _build_mft_record(flags=0, name="Old_Slides.pptx", parent_ref=7, is_resident=False, data_lcn=34, data_clusters=c_invalid, real_size=len(invalid_pptx)))

    path.write_bytes(bytes(img))
    return path


def build_synthetic_fat32_image(path: Path) -> Path:
    """Create a synthetic FAT32 image with a deleted PDF file (0xE5 + LFN)."""
    bps = 512
    spc = 8  # 4096 byte clusters
    cluster_size = bps * spc
    reserved = 8
    num_fats = 2
    fat_sectors = 8
    data_start = (reserved + num_fats * fat_sectors) * bps
    img = bytearray(data_start + 16 * cluster_size)

    # Boot sector
    struct.pack_into("<H", img, 11, bps)
    img[13] = spc
    struct.pack_into("<H", img, 14, reserved)
    img[16] = num_fats
    struct.pack_into("<I", img, 36, fat_sectors)
    struct.pack_into("<I", img, 44, 2)  # root cluster = 2
    img[82:90] = b"FAT32   "

    # FAT marks cluster 2 as EOC
    fat_off = reserved * bps
    struct.pack_into("<I", img, fat_off + 2 * 4, 0x0FFFFFFF)

    pdf_bytes = make_valid_pdf(1)
    # Place PDF at cluster 4
    c4_off = data_start + (4 - 2) * cluster_size
    img[c4_off : c4_off + len(pdf_bytes)] = pdf_bytes

    # Root directory at cluster 2: deleted LFN + deleted SFN for "USB_Contract.pdf"
    root_off = data_start
    lfn = bytearray(32)
    lfn[0] = 0xE5  # Deleted LFN
    lfn[11] = 0x0F
    fname = "USB_Contract.pdf"
    padded = fname.encode("utf-16-le") + b"\x00\x00" + b"\xFF" * 30
    lfn[1:11] = padded[0:10]
    lfn[14:26] = padded[10:22]
    lfn[28:32] = padded[22:26]
    # Note: 16 chars needs 2 LFN entries (13 chars + 3 chars)
    lfn2 = bytearray(32)
    lfn2[0] = 0xE5
    lfn2[11] = 0x0F
    p1 = fname[:13].encode("utf-16-le")
    p2 = fname[13:].encode("utf-16-le") + b"\x00\x00" + b"\xFF" * 26
    lfn2[1:11] = p2[0:10]
    lfn2[14:26] = p2[10:22]
    lfn2[28:32] = p2[22:26]

    lfn1 = bytearray(32)
    lfn1[0] = 0xE5
    lfn1[11] = 0x0F
    lfn1[1:11] = p1[0:10]
    lfn1[14:26] = p1[10:22]
    lfn1[28:32] = p1[22:26]

    sfn = bytearray(32)
    sfn[0:11] = b"\xE5SB_CO~1PDF"
    sfn[11] = 0x20
    struct.pack_into("<H", sfn, 20, 0)
    struct.pack_into("<H", sfn, 26, 4)  # start cluster 4
    struct.pack_into("<I", sfn, 28, len(pdf_bytes))

    img[root_off : root_off + 32] = lfn2
    img[root_off + 32 : root_off + 64] = lfn1
    img[root_off + 64 : root_off + 96] = sfn

    path.write_bytes(bytes(img))
    return path


def build_synthetic_exfat_image(path: Path) -> Path:
    """Create a synthetic exFAT image with a deleted .docx entry (0x05/0x40/0x41)."""
    bps = 512
    cluster_size = 4096
    fat_sec = 24
    heap_sec = 32
    heap_off = heap_sec * bps
    img = bytearray(heap_off + 16 * cluster_size)

    img[3:11] = b"EXFAT   "
    struct.pack_into("<I", img, 80, fat_sec)
    struct.pack_into("<I", img, 88, heap_sec)
    struct.pack_into("<I", img, 96, 2)  # root cluster 2
    img[108] = 9  # 512 bytes/sector
    img[109] = 3  # 8 sectors/cluster = 4096

    # FAT EOC for root cluster 2
    struct.pack_into("<I", img, fat_sec * bps + 2 * 4, 0xFFFFFFFF)

    docx_bytes = make_valid_docx("ExFAT Document", "Recovered from removable exFAT drive.")
    c5_off = heap_off + (5 - 2) * cluster_size
    img[c5_off : c5_off + len(docx_bytes)] = docx_bytes

    root_off = heap_off
    # Entry 0: Deleted File Entry (0x05), SecondaryCount=2
    e0 = bytearray(32)
    e0[0] = 0x05
    e0[1] = 2
    struct.pack_into("<H", e0, 4, 0x0020)

    # Entry 1: Deleted Stream Extension (0x40)
    e1 = bytearray(32)
    e1[0] = 0x40
    e1[1] = 0x03  # NoFatChain
    struct.pack_into("<I", e1, 20, 5)  # first cluster 5
    struct.pack_into("<Q", e1, 24, len(docx_bytes))

    # Entry 2: Deleted File Name (0x41)
    e2 = bytearray(32)
    e2[0] = 0x41
    nm = "ExfatMemo.docx".encode("utf-16-le")
    e2[2 : 2 + len(nm)] = nm

    img[root_off : root_off + 32] = e0
    img[root_off + 32 : root_off + 64] = e1
    img[root_off + 64 : root_off + 96] = e2

    path.write_bytes(bytes(img))
    return path


def build_synthetic_recycle_bin(root_dir: Path) -> Path:
    """Create a synthetic $Recycle.Bin structure with $I v2 metadata and $R document files."""
    sid_dir = root_dir / "$Recycle.Bin" / "S-1-5-21-1000"
    sid_dir.mkdir(parents=True, exist_ok=True)

    docs = [
        ("ABC123.docx", r"C:\Users\Demo\Documents\Recycled_Letter.docx", make_valid_docx("Recycled Letter", "Hello from Recycle Bin!")),
        ("DEF456.pdf", r"C:\Users\Demo\Desktop\Tax_Form.pdf", make_valid_pdf(1)),
    ]
    for suffix_name, orig_path, content in docs:
        (sid_dir / f"$R{suffix_name}").write_bytes(content)
        path_utf16 = (orig_path + "\x00").encode("utf-16-le")
        header = struct.pack("<qqqI", 2, len(content), 133800000000000000, len(orig_path) + 1)
        (sid_dir / f"$I{suffix_name}").write_bytes(header + path_utf16)

    return root_dir


@pytest.fixture
def synthetic_ntfs_image(tmp_path: Path) -> Path:
    return build_synthetic_ntfs_image(tmp_path / "test_ntfs.img")


@pytest.fixture
def synthetic_fat32_image(tmp_path: Path) -> Path:
    return build_synthetic_fat32_image(tmp_path / "test_fat32.img")


@pytest.fixture
def synthetic_exfat_image(tmp_path: Path) -> Path:
    return build_synthetic_exfat_image(tmp_path / "test_exfat.img")


@pytest.fixture
def synthetic_recycle_root(tmp_path: Path) -> Path:
    return build_synthetic_recycle_bin(tmp_path / "fake_drive")
