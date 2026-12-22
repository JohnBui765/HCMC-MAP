#!/usr/bin/env python3
"""Build the map data embedded in index.html (<script id="map-data">).

Two levels of Hồ Chí Minh City, as merged on 1 July 2025 (Resolution 202/2025/QH15), on a map of
the whole of Vietnam:
  w  the 168 commune-level units in force since 1 July 2025 (113 wards, 54 communes, 1 special
     zone; Resolution 1685/NQ-UBTVQH15), grouped by the former district each lies in, among the
     34 provinces of today;
  d  the 38 former district-level units of 30 June 2025 (22 of the old city, 9 of Bình Dương,
     7 of Bà Rịa – Vũng Tàu), grouped by the former province, among the 63 provinces of before.
Since build 11 the four provinces around the city are drawn by their own units too (w.more, d.more):
  the 417 commune-level units of Lâm Đồng (124), Đồng Tháp (102), Tây Ninh (96) and Đồng Nai (95),
  585 wards in all; and the 98 former district-level units of the nine provinces they were formed
  from (Lâm Đồng 11, Đắk Nông 8, Bình Thuận 10, Đồng Nai 11, Bình Phước 11, Tây Ninh 9, Long An 15,
  Đồng Tháp 12, Tiền Giang 11), 136 districts in all. They are for bearings and cards: Learn's chips,
  the table, practice and progress cover the city's 168 and 38 alone.

Inputs
  <provinces-db>   a checkout of github.com/thanglequoc/vietnamese-provinces-database (MIT). Used:
                     json/geojson/<NN_province>/wards/*.geojson    the 585 units of the city and the
                                                                  four provinces: code, name, area
                     json/geojson/*/*.geojson                      the 34 provinces: code, area
                     json/full_json_generated_data_vn_units.json   the 34 provinces: name, kind
                     dataset-generation-scripts/resources/gis/sapnhapbando_geo_objects.sql
                                                                  what each unit was formed from
                   Shapes and areas were collected from sapnhap.bando.com.vn.
  <adm2.geojson>   geoBoundaries VNM ADM2 (OCHA ROAP and the Government of Viet Nam, 2020,
                   CC BY 3.0 IGO): the former district boundaries.
  <mapping-dir>    the data folder of github.com/Dorabot-io/sap-nhap-2025 (CC BY 4.0); its
                   ho-chi-minh, lam-dong, dong-nai, tay-ninh and dong-thap .csv: every old commune,
                   its old district and the new unit it went into, wholly or in part, copied from
                   Resolutions 1685, 1671, 1662, 1682 and 1663/NQ-UBTVQH15.
  <vietnam63.html> the index.html of the owner's Vietnam 63 app (github.com/JohnBui765/My-country-terrain-1):
                   the 63 provinces (the same 2020 district boundaries, merged), Hoàng Sa and Trường Sa,
                   which of the 34 each went into, area and 2021 population (Statistical Yearbook of
                   Vietnam 2021), the neighbouring countries (Natural Earth, public domain) and the
                   names of seas, countries and capitals.
Requires Python 3.10+, numpy, and shapely 2.1+ with GEOS 3.12+ (pip install numpy shapely).

Usage
  python3 -I build_data.py <provinces-db> <adm2.geojson> <mapping-dir> <vietnam63.html> [out.json]
  With out.json the data is written there instead of into index.html (for a look before injecting).
  LOOSE=1 turns the colour check into a warning.

What it does
  1. Everything is projected with Lambert's azimuthal equal-area projection centred at 16° N,
     106° E, in units of 10 m: areas are true, and distances true to 0.25% on the mainland
     (0.6% at the far end of Trường Sa).
  2. The 168 shapes are noded into one network of borders and rebuilt from its faces, so that
     neighbours share every edge exactly (42 of them did not quite match in the source).
  3. Which former districts each unit came from is read from the resolution (the mapping). A unit
     from one district goes to it whole; a unit from two or more is cut along the 2020 district
     lines, between those districts only. The former districts are then the union of their pieces,
     so both levels share one set of borders.
  4. All 585 units are simplified together (shapely.coverage_simplify), so shared borders stay
     shared: the city's at 10 m, the provinces' inner borders at 30 m, their outer edge kept. The provinces around are fitted to the city's outline: gaps go to the neighbour that
     borders them, or else to the sea. The 63 are grouped into the 34 by Resolution 202/2025/QH15.
  5. Colours: the provinces take eight jade tones; each former district takes a hue at least 40°
     from its neighbours', and its wards close shades of it. Wards of different former districts,
     wards and the provinces across the city's edge, districts, and provinces are at least ΔE 0.045
     apart in OKLab; wards inside one former district at least 0.025, the seams between them doing
     the rest. The provinces' wards sit in bigger clusters and take six shades of a hue, the
     city's five. All in normal vision and simulated red–green colour blindness, light and dark mode.
"""
import json, math, os, re, sys, glob
from datetime import date
from pathlib import Path

import shapely
from shapely.geometry import LineString, MultiPolygon, Polygon, box, shape, Point
from shapely.ops import polylabel, polygonize, unary_union, transform
from shapely.strtree import STRtree

ROOT = Path(__file__).resolve().parent
INDEX = ROOT / 'index.html'

# ---------------------------------------------------------------- projection (same as the app)
# Lambert azimuthal equal-area, centred on Vietnam: every area keeps its true size, and lengths are
# within 0.21 % of true on the mainland and up to 0.61 % at the far end of Trường Sa (1,400 km from
# the centre). One unit is 10 m; y grows
# southward. ORIGIN puts the top-left corner of the drawn window at (0, 0); set by set_window().
import numpy as np
LAT0, LON0 = 16.0, 106.0
RADIUS = 6371008.8 / 10                    # the Earth's mean radius, in units of 10 m
ORIGIN = [0.0, 0.0]
M_PER_UNIT = 10.0
def _laea(lon, lat):
    p, l, p1 = np.radians(lat), np.radians(np.asarray(lon, dtype=float) - LON0), math.radians(LAT0)
    k = np.sqrt(2 / (1 + math.sin(p1) * np.sin(p) + math.cos(p1) * np.cos(p) * np.cos(l)))
    return RADIUS * k * np.cos(p) * np.sin(l), -RADIUS * k * (math.cos(p1) * np.sin(p) - math.sin(p1) * np.cos(p) * np.cos(l))
def xy(lon, lat):
    x, y = _laea(lon, lat)
    return x - ORIGIN[0], y - ORIGIN[1]
def P(lon, lat):
    x, y = xy(lon, lat)
    return [round(float(x)), round(float(y))]
def proj(g): return shapely.transform(g, lambda a: np.column_stack(xy(a[:, 0], a[:, 1])))
def km2(g): return g.area * 1e-4          # equal-area: one unit² is 100 m² everywhere
def imerc(m): return (2 * math.atan(math.exp(m * math.pi / 180)) - math.pi / 2) * 180 / math.pi

# ---------------------------------------------------------------- compact path codec
# "M x yl dx dy dx dy ... z" with integer units; negative numbers carry their own separator.
def enc_num(n, first=False):
    return str(n) if (n < 0 or first) else ' ' + str(n)

def encode(rings):
    parts = []
    for ring in rings:
        pts = []
        for x, y in ring:
            p = (int(round(x)), int(round(y)))
            if not pts or p != pts[-1]: pts.append(p)
        if len(pts) > 2 and pts[0] == pts[-1]: pts.pop()
        if len(pts) < 3: continue
        s = f'M{pts[0][0]} {pts[0][1]}l'
        first = True
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            s += enc_num(bx - ax, first) + enc_num(by - ay)
            first = False
        parts.append(s + 'z')
    return ''.join(parts)

def encode_lines(lines):
    parts = []
    for ln in lines:
        pts = []
        for x, y in ln:
            p = (int(round(x)), int(round(y)))
            if not pts or p != pts[-1]: pts.append(p)
        if len(pts) < 2: continue
        s = f'M{pts[0][0]} {pts[0][1]}l'
        first = True
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            s += enc_num(bx - ax, first) + enc_num(by - ay)
            first = False
        parts.append(s + 'z')
    return ''.join(parts)

def parse_rings(d):
    out = []
    for m in re.finditer(r'M(-?\d+) (-?\d+)l([^z]*)z', d):
        x, y = int(m.group(1)), int(m.group(2))
        ring = [(x, y)]
        nums = list(map(int, re.findall(r'-?\d+', m.group(3))))
        for i in range(0, len(nums) - 1, 2):
            x += nums[i]; y += nums[i + 1]; ring.append((x, y))
        out.append(ring)
    return out

def polys_of(g):
    if g.is_empty: return []
    if isinstance(g, Polygon): return [g]
    return [q for q in getattr(g, 'geoms', []) if isinstance(q, Polygon) and not q.is_empty] + \
           [r for q in getattr(g, 'geoms', []) if not isinstance(q, Polygon) for r in polys_of(q)]

def rings_of(g):
    return [r for p in polys_of(g) for r in [list(p.exterior.coords)] + [list(h.coords) for h in p.interiors]]

def lines_of(g):
    if g.is_empty: return []
    if isinstance(g, LineString): return [list(g.coords)]
    out = []
    for q in getattr(g, 'geoms', []): out.extend(lines_of(q))
    return out

def bbox(points):
    xs = [p[0] for p in points]; ys = [p[1] for p in points]
    return [min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)]

def ring_area(r):
    return abs(sum(r[i - 1][0] * r[i][1] - r[i][0] * r[i - 1][1] for i in range(len(r)))) / 2

def clean(g):
    g = shapely.make_valid(g)
    return unary_union(polys_of(g)) if not isinstance(g, (Polygon, MultiPolygon)) else g

# ---------------------------------------------------------------- the former districts
# Province 0 = the old Hồ Chí Minh City, 1 = Bình Dương, 2 = Bà Rịa – Vũng Tàu.
PROVINCES = [
    {'num': 'I', 'en': 'Former Hồ Chí Minh City', 'short': 'Former HCMC', 'label': 'HỒ CHÍ MINH CITY', 'code': '79', 'p34': '79', 'tinh': 'ho chi minh'},
    {'num': 'II', 'en': 'Former Bình Dương Province', 'short': 'Bình Dương', 'label': 'BÌNH DƯƠNG', 'code': '74', 'p34': '79', 'tinh': 'binh duong'},
    {'num': 'III', 'en': 'Former Bà Rịa – Vũng Tàu Province', 'short': 'Bà Rịa – Vũng Tàu', 'label': 'BÀ RỊA – VŨNG TÀU', 'code': '77', 'p34': '79', 'tinh': 'ba ria'},
]
# The nine provinces of 30 June 2025 around the city (index 3 on), each part of one of today's four.
PROVINCES_MORE = [
    ('Lâm Đồng', '68', '68', 'lam dong'), ('Đắk Nông', '67', '68', 'dak nong'), ('Bình Thuận', '60', '68', 'binh thuan'),
    ('Đồng Nai', '75', '75', 'dong nai'), ('Bình Phước', '70', '75', 'binh phuoc'),
    ('Tây Ninh', '72', '80', 'tay ninh'), ('Long An', '80', '80', 'long an'),
    ('Đồng Tháp', '87', '82', 'dong thap'), ('Tiền Giang', '82', '82', 'tien giang'),
]
PROVINCES += [{'num': num, 'en': f'Former {n} Province', 'short': n, 'label': n.upper(), 'code': c, 'p34': p34, 'tinh': t}
              for num, (n, c, p34, t) in zip('IV V VI VII VIII IX X XI XII'.split(), PROVINCES_MORE)]
# Today's provinces whose wards are drawn: the city (79) and the four around it, with their folders.
P34_DIRS = {'79': '79_ho_chi_minh', '68': '68_lam_dong', '75': '75_dong_nai', '80': '80_tay_ninh', '82': '82_dong_thap'}
P34_CSV = {'79': 'ho-chi-minh', '68': 'lam-dong', '75': 'dong-nai', '80': 'tay-ninh', '82': 'dong-thap'}
P34_NAME = {'79': 'Hồ Chí Minh City', '68': 'Lâm Đồng Province', '75': 'Đồng Nai City', '80': 'Tây Ninh Province', '82': 'Đồng Tháp Province'}
# id, geoBoundaries names (2020; merged where the units were merged before 2025), name, type, province.
# Types as on 30 June 2025: quận (urban district), huyện (rural district), thành phố (city).
DISTRICTS = [
    # The old city, in the order of the national statistical code list.
    ('q1', ['Quan 1'], 'Quận 1', 'quận', 0), ('q12', ['Quan 12'], 'Quận 12', 'quận', 0),
    ('gvap', ['Go Vap'], 'Gò Vấp', 'quận', 0), ('bthanh', ['Binh Thanh'], 'Bình Thạnh', 'quận', 0),
    ('tbinh', ['Tan Binh'], 'Tân Bình', 'quận', 0), ('tphu', ['Tan Phu'], 'Tân Phú', 'quận', 0),
    ('pnhuan', ['Phu Nhuan'], 'Phú Nhuận', 'quận', 0),
    ('tduc', ['Thu Duc', 'Quan 9', 'Quan 2'], 'Thủ Đức', 'thành phố', 0),
    ('q3', ['Quan 3'], 'Quận 3', 'quận', 0), ('q10', ['Quan 10'], 'Quận 10', 'quận', 0),
    ('q11', ['Quan 11'], 'Quận 11', 'quận', 0), ('q4', ['Quan 4'], 'Quận 4', 'quận', 0),
    ('q5', ['Quan 5'], 'Quận 5', 'quận', 0), ('q6', ['Quan 6'], 'Quận 6', 'quận', 0),
    ('q8', ['Quan 8'], 'Quận 8', 'quận', 0), ('btan', ['Binh Tan'], 'Bình Tân', 'quận', 0),
    ('q7', ['Quan 7'], 'Quận 7', 'quận', 0),
    ('cchi', ['Cu Chi'], 'Củ Chi', 'huyện', 0), ('hmon', ['Hoc Mon'], 'Hóc Môn', 'huyện', 0),
    ('bchanh', ['Binh Chanh'], 'Bình Chánh', 'huyện', 0), ('nbe', ['Nha Be'], 'Nhà Bè', 'huyện', 0),
    ('cgio', ['Can Gio'], 'Cần Giờ', 'huyện', 0),
    # Bình Dương.
    ('tdm', ['Thu Dau Mot'], 'Thủ Dầu Một', 'thành phố', 1), ('bbang', ['Bau Bang'], 'Bàu Bàng', 'huyện', 1),
    ('dtieng', ['Dau Tieng'], 'Dầu Tiếng', 'huyện', 1), ('bcat', ['Ben Cat'], 'Bến Cát', 'thành phố', 1),
    ('pgiao', ['Phu Giao'], 'Phú Giáo', 'huyện', 1), ('tuyen', ['Tan Uyen'], 'Tân Uyên', 'thành phố', 1),
    ('dian', ['Di An'], 'Dĩ An', 'thành phố', 1), ('tan', ['Thuan An'], 'Thuận An', 'thành phố', 1),
    ('btuyen', ['Bac Tan Uyen'], 'Bắc Tân Uyên', 'huyện', 1),
    # Bà Rịa – Vũng Tàu.
    ('vtau', ['Vung Tau'], 'Vũng Tàu', 'thành phố', 2), ('bria', ['Ba Ria'], 'Bà Rịa', 'thành phố', 2),
    ('cduc', ['Chau Duc'], 'Châu Đức', 'huyện', 2), ('xmoc', ['Xuyen Moc'], 'Xuyên Mộc', 'huyện', 2),
    ('ldat', ['Long Dien', 'Dat Do'], 'Long Đất', 'huyện', 2), ('pmy', ['Tan Thanh'], 'Phú Mỹ', 'thành phố', 2),
    ('cdao', ['Con Dao'], 'Côn Đảo', 'huyện', 2),
    # The nine provinces around (index 3 on), as listed in the merger tables (huyen_cu). Ids are letters
    # only, with the province's two letters first, so none clashes with the city's.
    # Lâm Đồng. Đạ Tẻh was merged into Đạ Huoai before 2025 (geoBoundaries keeps both).
    ('lddalat', ['Da Lat'], 'Đà Lạt', 'thành phố', 3), ('ldbaoloc', ['Bao Loc'], 'Bảo Lộc', 'thành phố', 3),
    ('ldbaolam', ['Bao Lam'], 'Bảo Lâm', 'huyện', 3), ('ldcattien', ['Cat Tien'], 'Cát Tiên', 'huyện', 3),
    ('lddahuoai', ['Da Huoai', 'Da Teh'], 'Đạ Huoai', 'huyện', 3), ('lddamrong', ['Dam Rong'], 'Đam Rông', 'huyện', 3),
    ('lddilinh', ['Di Linh'], 'Di Linh', 'huyện', 3), ('lddonduong', ['Don Duong'], 'Đơn Dương', 'huyện', 3),
    ('ldductrong', ['Duc Trong'], 'Đức Trọng', 'huyện', 3), ('ldlacduong', ['Lac Duong'], 'Lạc Dương', 'huyện', 3),
    ('ldlamha', ['Lam Ha'], 'Lâm Hà', 'huyện', 3),
    # Đắk Nông.
    ('dngianghia', ['Gia Nghia'], 'Gia Nghĩa', 'thành phố', 4), ('dncujut', ['Cu Jut'], 'Cư Jút', 'huyện', 4),
    ('dndakglong', ['Dak Glong'], 'Đăk Glong', 'huyện', 4), ('dndakmil', ['Dak Mil'], 'Đắk Mil', 'huyện', 4),
    ('dndakrlap', ['Dak Rlap'], "Đắk R'Lấp", 'huyện', 4), ('dndaksong', ['Dak Song'], 'Đắk Song', 'huyện', 4),
    ('dnkrongno', ['Krong No'], 'Krông Nô', 'huyện', 4), ('dntuyduc', ['Tuy Duc'], 'Tuy Đức', 'huyện', 4),
    # Bình Thuận.
    ('btphanthiet', ['Phan Thiet'], 'Phan Thiết', 'thành phố', 5), ('btlagi', ['La Gi'], 'La Gi', 'thị xã', 5),
    ('btbacbinh', ['Bac Binh'], 'Bắc Bình', 'huyện', 5), ('btduclinh', ['Duc Linh'], 'Đức Linh', 'huyện', 5),
    ('bthamtan', ['Ham Tan'], 'Hàm Tân', 'huyện', 5), ('bthtbac', ['Ham Thuan Bac'], 'Hàm Thuận Bắc', 'huyện', 5),
    ('bthtnam', ['Ham Thuan Nam'], 'Hàm Thuận Nam', 'huyện', 5), ('btphuqui', ['Phu Quy'], 'Phú Quí', 'huyện', 5),
    ('bttanhlinh', ['Tanh Linh'], 'Tánh Linh', 'huyện', 5), ('bttuyphong', ['Tuy Phong'], 'Tuy Phong', 'huyện', 5),
    # Đồng Nai.
    ('dibienhoa', ['Bien Hoa'], 'Biên Hòa', 'thành phố', 6), ('dilongkhanh', ['Long Khanh'], 'Long Khánh', 'thành phố', 6),
    ('dicammy', ['Cam My'], 'Cẩm Mỹ', 'huyện', 6), ('didinhquan', ['Dinh Quan'], 'Định Quán', 'huyện', 6),
    ('dilongthanh', ['Long Thanh'], 'Long Thành', 'huyện', 6), ('dinhontrach', ['Nhon Trach'], 'Nhơn Trạch', 'huyện', 6),
    ('ditanphu', ['Tan Phu'], 'Tân Phú', 'huyện', 6), ('dithongnhat', ['Thong Nhat'], 'Thống Nhất', 'huyện', 6),
    ('ditrangbom', ['Trang Bom'], 'Trảng Bom', 'huyện', 6), ('divinhcuu', ['Vinh Cuu'], 'Vĩnh Cửu', 'huyện', 6),
    ('dixuanloc', ['Xuan Loc'], 'Xuân Lộc', 'huyện', 6),
    # Bình Phước. Phú Riềng (split from Bù Gia Mập in 2015) has no geoBoundaries shape: it is cut
    # out of Bù Gia Mập's along the new units it went into (see main).
    ('bpdongxoai', ['Dong Xoai'], 'Đồng Xoài', 'thành phố', 7), ('bpbinhlong', ['Binh Long'], 'Bình Long', 'thị xã', 7),
    ('bpchonthanh', ['Chon Thanh'], 'Chơn Thành', 'thị xã', 7), ('bpphuoclong', ['Phuoc Long'], 'Phước Long', 'thị xã', 7),
    ('bpbudang', ['Bu Dang'], 'Bù Đăng', 'huyện', 7), ('bpbudop', ['Bu Dop'], 'Bù Đốp', 'huyện', 7),
    ('bpbugiamap', ['Bu Gia Map'], 'Bù Gia Mập', 'huyện', 7), ('bpdongphu', ['Dong Phu'], 'Đồng Phú', 'huyện', 7),
    ('bphonquan', ['Hon Quan'], 'Hớn Quản', 'huyện', 7), ('bplocninh', ['Loc Ninh'], 'Lộc Ninh', 'huyện', 7),
    ('bpphurieng', [], 'Phú Riềng', 'huyện', 7),
    # Tây Ninh.
    ('tntayninh', ['Tay Ninh'], 'Tây Ninh', 'thành phố', 8), ('tnhoathanh', ['Hoa Thanh'], 'Hòa Thành', 'thị xã', 8),
    ('tntrangbang', ['Trang Bang'], 'Trảng Bàng', 'thị xã', 8), ('tnbencau', ['Ben Cau'], 'Bến Cầu', 'huyện', 8),
    ('tnchauthanh', ['Chau Thanh'], 'Châu Thành', 'huyện', 8), ('tndmchau', ['Duong Minh Chau'], 'Dương Minh Châu', 'huyện', 8),
    ('tngodau', ['Go Dau'], 'Gò Dầu', 'huyện', 8), ('tntanbien', ['Tan Bien'], 'Tân Biên', 'huyện', 8),
    ('tntanchau', ['Tan Chau'], 'Tân Châu', 'huyện', 8),
    # Long An.
    ('latanan', ['Tan An'], 'Tân An', 'thành phố', 9), ('lakientuong', ['Kien Tuong'], 'Kiến Tường', 'thị xã', 9),
    ('labenluc', ['Ben Luc'], 'Bến Lức', 'huyện', 9), ('lacanduoc', ['Can Duoc'], 'Cần Đước', 'huyện', 9),
    ('lacangiuoc', ['Can Giuoc'], 'Cần Giuộc', 'huyện', 9), ('lachauthanh', ['Chau Thanh'], 'Châu Thành', 'huyện', 9),
    ('laduchoa', ['Duc Hoa'], 'Đức Hòa', 'huyện', 9), ('laduchue', ['Duc Hue'], 'Đức Huệ', 'huyện', 9),
    ('lamochoa', ['Moc Hoa'], 'Mộc Hóa', 'huyện', 9), ('latanhung', ['Tan Hung'], 'Tân Hưng', 'huyện', 9),
    ('latanthanh', ['Tan Thanh'], 'Tân Thạnh', 'huyện', 9), ('latantru', ['Tan Tru'], 'Tân Trụ', 'huyện', 9),
    ('lathanhhoa', ['Thanh Hoa'], 'Thạnh Hóa', 'huyện', 9), ('lathuthua', ['Thu Thua'], 'Thủ Thừa', 'huyện', 9),
    ('lavinhhung', ['Vinh Hung'], 'Vĩnh Hưng', 'huyện', 9),
    # Đồng Tháp.
    ('dtcaolanhtp', ['Thi xa Cao Lanh'], 'Cao Lãnh', 'thành phố', 10), ('dthongngutp', ['Thi xa Hong Ngu'], 'Hồng Ngự', 'thành phố', 10),
    ('dtsadec', ['Sa Dec'], 'Sa Đéc', 'thành phố', 10), ('dtcaolanh', ['Huyen Cao Lanh'], 'Cao Lãnh', 'huyện', 10),
    ('dtchauthanh', ['Chau Thanh'], 'Châu Thành', 'huyện', 10), ('dthongngu', ['Huyen Hong Ngu'], 'Hồng Ngự', 'huyện', 10),
    ('dtlaivung', ['Lai Vung'], 'Lai Vung', 'huyện', 10), ('dtlapvo', ['Lap Vo'], 'Lấp Vò', 'huyện', 10),
    ('dttamnong', ['Tam Nong'], 'Tam Nông', 'huyện', 10), ('dttanhong', ['Tan Hong'], 'Tân Hồng', 'huyện', 10),
    ('dtthanhbinh', ['Thanh Binh'], 'Thanh Bình', 'huyện', 10), ('dtthapmuoi', ['Thap Muoi'], 'Tháp Mười', 'huyện', 10),
    # Tiền Giang.
    ('tgmytho', ['My Tho'], 'Mỹ Tho', 'thành phố', 11), ('tggocong', ['Go Cong'], 'Gò Công', 'thành phố', 11),
    ('tgcailaytx', ['Thi xa Cai Lay'], 'Cai Lậy', 'thị xã', 11), ('tgcaibe', ['Cai Be'], 'Cái Bè', 'huyện', 11),
    ('tgcailay', ['Huyen Cai Lay'], 'Cai Lậy', 'huyện', 11), ('tgchauthanh', ['Chau Thanh'], 'Châu Thành', 'huyện', 11),
    ('tgchogao', ['Cho Gao'], 'Chợ Gạo', 'huyện', 11), ('tggcdong', ['Go Cong Dong'], 'Gò Công Đông', 'huyện', 11),
    ('tggctay', ['Go Cong Tay'], 'Gò Công Tây', 'huyện', 11), ('tgtpdong', ['Tan Phu Dong'], 'Tân Phú Đông', 'huyện', 11),
    ('tgtanphuoc', ['Tan Phuoc'], 'Tân Phước', 'huyện', 11),
]
N_CITY_D = 38                                    # the city's own districts come first
D_NOTES = {
    'tduc': 'A city within the city from 1 January 2021, formed from District 2, District 9 and the old Thủ Đức District (Resolution 1111/NQ-UBTVQH14).',
    'ldat': 'Formed on 1 January 2025 by merging Long Điền and Đất Đỏ districts (Resolution 1256/NQ-UBTVQH15).',
    'pmy': 'Tân Thành District until 2018, then the town of Phú Mỹ; the 2025 resolution calls it a city.',
    'cdao': 'The Côn Đảo islands, about 180 km south of Vũng Tàu. Since 1 July 2025 the whole district has been one special zone.',
    'cgio': 'The old city’s only district on the sea, and home of the Cần Giờ mangrove forest.',
}

# ---------------------------------------------------------------- inputs
def load_feature(path):
    d = json.loads(Path(path).read_text(encoding='utf-8'))
    f = d['features'][0] if 'features' in d else d
    return shape(f['geometry']), f.get('properties', {})

import unicodedata
def bare(s): return ''.join(ch for ch in unicodedata.normalize('NFD', s.lower()) if unicodedata.category(ch) != 'Mn').replace('đ', 'd').replace('’', "'")

def load_units(db):
    """The wards and communes of 1 July 2025 of the city (168) and of the four provinces around it (417).
    Each keeps 'p34', the code of the province it is in today."""
    units = []
    sql = (Path(db) / 'dataset-generation-scripts/resources/gis/sapnhapbando_geo_objects.sql').read_text(encoding='utf-8')
    for p34, folder in P34_DIRS.items():
        mine = []
        for p in sorted(glob.glob(str(Path(db) / f'json/geojson/{folder}/wards/*.geojson'))):
            g, pr = load_feature(p)
            mine.append({'code': pr['code'], 'name': pr['name'], 'full': pr['fullName'], 'areaOfficial': pr['areaKm2'],
                         'p34': p34, 'geom': clean(proj(clean(g)))})
        before = {m.group(1): (m.group(2), m.group(3)) for m in
                  re.finditer(r"\('(\d{5})', '((?:[^']|'')+)', '%s', '(?:[^']|'')+', '((?:[^']|'')*)', NULL, NULL\)" % p34, sql)}
        before = {k: (a.replace("''", "'"), b.replace("''", "'")) for k, (a, b) in before.items()}
        # The JSON places some tone marks the new way (Hoà); the merger text, like official documents,
        # the traditional way (Hòa). Names are taken from the merger text, after checking they agree.
        # A unit the merger text lacks keeps the JSON's name, and its sources come from the merger table.
        for u in mine:
            if u['code'] in before:
                nm, txt = before[u['code']]
                assert bare(nm) == bare(u['full']), (nm, u['full'])
                u['full'] = unicodedata.normalize('NFC', nm)
                u['from'] = txt
            else:
                u['full'] = unicodedata.normalize('NFC', u['full']); u['from'] = ''
                print(f"   not in the merger text: {u['full']} ({u['code']})")
            kind = next(k for k in ('phường', 'xã', 'đặc khu') if u['full'].lower().startswith(k + ' '))
            u['type'] = kind
            u['name'] = u['full'][len(kind) + 1:]
        units += mine
    counts = {p: sum(u['p34'] == p for u in units) for p in P34_DIRS}
    assert counts == {'79': 168, '68': 124, '75': 95, '80': 96, '82': 102}, counts
    kinds = [u['type'] for u in units if u['p34'] == '79']
    assert (kinds.count('phường'), kinds.count('xã'), kinds.count('đặc khu')) == (113, 54, 1), kinds
    return units

TYPE_OF = {'Huyện': 'huyện', 'Quận': 'quận', 'Thành phố': 'thành phố', 'Thị xã': 'thị xã'}
def province_of(tinh):
    t = bare(tinh)
    hits = [i for i, pr in enumerate(PROVINCES) if pr['tinh'] in t]
    assert len(hits) == 1, tinh
    return hits[0]

def district_id(huyen, tinh):
    kind = next(k for k in TYPE_OF if huyen.startswith(k + ' '))
    name = huyen[len(kind) + 1:]
    if kind == 'Quận' and name[0].isdigit(): name = 'Quận ' + name
    if name == 'Long Điền': name = 'Long Đất'      # merged into Long Đất on 1 January 2025
    pi = province_of(tinh)
    ids = [d[0] for d in DISTRICTS if d[4] == pi and d[2] == name]
    if len(ids) > 1: ids = [d[0] for d in DISTRICTS if d[4] == pi and d[2] == name and d[3] == TYPE_OF[kind]]
    assert len(ids) == 1, (huyen, tinh, ids)
    return ids[0]

def load_mapping(folder, units):
    """What each unit was formed from, from the merger tables of the five provinces."""
    import csv
    rows = []
    for p34, f in P34_CSV.items():
        rows += [dict(r, p34=p34) for r in csv.DictReader(open(Path(folder) / f'{f}.csv', encoding='utf-8-sig'))]
    by_full = {(u['p34'], u['full']): u for u in units}
    by_bare = {(u['p34'], bare(u['full'])): u for u in units}
    # Ten communes of Đồng Nai became wards when it became a city (30 April 2026): match on the name alone.
    by_name = {(u['p34'], bare(u['name'])): u for u in units}
    strip = lambda s: re.sub(r'^(phuong|xa|dac khu) ', '', bare(s))
    for u in units: u['dset'], u['src'] = [], []
    # The resolution lists the units of 30 June 2025. A row for an older unit, merged into one of them
    # in an earlier round, shows through that unit (qua_don_vi), and its 'phan' describes the older
    # unit, not the 2025 one: old Phường 13 (Gò Vấp) was split in January 2025 between Phường 14 and
    # Phường 15, which then went wholly into An Hội Tây and An Hội Đông. So a 2025 unit counts as
    # partly taken only when it went into more than one new unit, or its own row says so.
    targets, own_part = {}, {}
    for r in rows:
        key = (r['qua_don_vi'] or r['xa_cu'], district_id(r['huyen_cu'], r['tinh_cu']))
        targets.setdefault(key, set()).add((r['p34'], bare(r['xa_moi'])))
        if not r['qua_don_vi']: own_part[key] = own_part.get(key, False) or r['phan'] != 'toan_bo'
    for r in rows:
        u = by_full.get((r['p34'], r['xa_moi'])) or by_bare.get((r['p34'], bare(r['xa_moi']))) or by_name[(r['p34'], strip(r['xa_moi']))]
        did = district_id(r['huyen_cu'], r['tinh_cu'])
        if did not in u['dset']: u['dset'].append(did)
        old = r['qua_don_vi'] or r['xa_cu']
        if not any(x[0] == old and x[1] == did for x in u['src']):
            u['src'].append([old, did, len(targets[(old, did)]) > 1 or own_part.get((old, did), False)])
    for u in units: assert u['dset'], u['full']
    for u in units:
        if not u['from']: u['from'] = ', '.join(x[0] for x in u['src'])
    by_p = {}
    for u in units: by_p[u['p34']] = by_p.get(u['p34'], 0) + (len(u['dset']) > 1)
    print(f"mapping: {len(rows)} rows; units from 2+ former districts: {by_p}")

def load_districts(adm2_path, units):
    """Each former district's 2020 shape. Names repeat (ten 'Chau Thanh'), so among the features of that
    name the one that overlaps most the units the resolution assigns to the district is taken."""
    G = json.loads(Path(adm2_path).read_text(encoding='utf-8'))
    region = unary_union([u['geom'] for u in units]).buffer(0)
    x0, y0, x1, y1 = region.bounds
    feats = {}
    for f in G['features']:
        g = shape(f['geometry'])
        if g.representative_point().distance(g) > 0: continue
        gp = clean(proj(clean(g)))
        if not gp.intersects(box(x0, y0, x1, y1)): continue
        feats.setdefault(f['properties']['shapeName'], []).append(gp)
    assigned = {}
    for u in units:
        for did in u['dset']: assigned.setdefault(did, []).append(u['geom'])
    out = []
    for did, keys, name, typ, prov in DISTRICTS:
        mine = unary_union(assigned[did]).buffer(0)
        parts = []
        for k in keys:
            best = max(feats[k], key=lambda g: g.intersection(mine).area)
            assert best.intersection(mine).area > 0.3 * min(best.area, mine.area), (did, k)
            parts.append(best)
        g = unary_union(parts).buffer(0) if parts else None
        out.append({'id': did, 'n': name, 'type': typ, 'prov': prov, 'gb': g, 'mine': mine})
    # Phú Riềng: cut from Bù Gia Mập's 2020 shape (which still covers it) along the new units it went
    # into. Four of its five are wholly its own; Phước Bình also took three communes of Phước Long, whose
    # own shape draws that line.
    pr = next(d for d in out if d['id'] == 'bpphurieng'); bgm = next(d for d in out if d['id'] == 'bpbugiamap')
    pl = next(d for d in out if d['id'] == 'bpphuoclong')
    pr['gb'] = bgm['gb'].intersection(pr['mine'].buffer(30)).difference(pl['gb']).buffer(0)
    bgm['gb'] = bgm['gb'].difference(pr['gb']).buffer(0)
    for d in out: del d['mine']
    return out

# ---------------------------------------------------------------- 1. one network of borders
def rebuild_faces(units, extra_lines):
    """Node every unit's boundary (and the extra cut lines) and polygonize. Each face goes to the
    unit that holds it; slivers where the source shapes did not quite meet go to a neighbour."""
    lines = unary_union([u['geom'].boundary for u in units] + extra_lines)
    faces = list(polygonize(lines))
    geoms = [u['geom'] for u in units]
    tree = STRtree(geoms)
    owner = []
    for f in faces:
        rp = f.representative_point()
        cands = [i for i in tree.query(f) if geoms[i].intersects(f)]
        best, ba = None, 0
        for i in cands:
            a = geoms[i].intersection(f).area
            if a > ba: best, ba = i, a
        owner.append(best if best is not None and ba > 0.5 * f.area else None)
    # Orphans: gaps between source shapes. Small ones join the neighbour with the longest shared edge.
    # A face outside the city's outline (where a cut line runs just past the edge) is never taken in.
    shell = unary_union([Polygon(p.exterior) for p in polys_of(unary_union(geoms))])
    outside = {k for k, f in enumerate(faces) if owner[k] is None and not shell.contains(f.representative_point())}
    orphans = sum(1 for o in owner if o is None) - len(outside)
    ftree = STRtree(faces)
    changed = True
    while changed:
        changed = False
        for k, f in enumerate(faces):
            if owner[k] is not None or k in outside: continue
            if km2(f) > 0.5: continue
            best, bl = None, 0
            for j in ftree.query(f.buffer(0.5)):
                if j == k or owner[j] is None: continue
                l = f.boundary.intersection(faces[j].boundary).length
                if l > bl: best, bl = owner[j], l
            if best is not None: owner[k] = best; changed = True
    gaps = [km2(f) for k, f in enumerate(faces) if owner[k] is None and k not in outside]
    print(f'faces: {len(faces):,}; gaps between source shapes: {orphans}, of which left as holes: {len(gaps)} '
          f'({sum(gaps):.3f} km²); outside the outline, left out: {len(outside)} ({sum(km2(faces[k]) for k in outside):.4f} km²)')
    return faces, owner

# ---------------------------------------------------------------- 2. former districts
TOLERANCE = 1.0      # coverage simplification, in units (10 m): close up, borders follow their real curves
TOLERANCE_MORE = 3.0  # the provinces around the city: 30 m (their wards are far larger; the edge with the city stays at 10 m)
def assign_districts(units, dists):
    gb = [d['gb'] for d in dists]
    idx = {d['id']: i for i, d in enumerate(dists)}
    for u in units:
        u['allowed'] = [idx[x] for x in u['dset']]
        g = u['geom']
        shares = [(gb[i].intersection(g).area, i) for i in range(len(gb))]
        tot = sum(a for a, _ in shares) or 1
        u['geo'] = sorted(((a / tot, i) for a, i in shares if a / tot >= 0.01), reverse=True)
        u['split'] = len(u['allowed']) > 1
        outside = sum(sh for sh, i in u['geo'] if i not in u['allowed'])
        if outside > 0.08:
            print(f"   2020 lines put {outside:.0%} of {u['full']} outside the districts it came from "
                  f"({', '.join(dists[i]['n'] for i in u['allowed'])}); the resolution wins")
    cuts = []
    for u in units:
        if not u['split']: continue
        # The old line runs a little past the unit's edge, so that noding joins it to that edge.
        reach = u['geom'].buffer(6)
        for i in u['allowed']: cuts.append(gb[i].boundary.intersection(reach))
    return cuts

def district_of_faces(units, dists, faces, owner):
    gb = [d['gb'] for d in dists]
    fd = []
    for k, f in enumerate(faces):
        u = units[owner[k]] if owner[k] is not None else None
        if u is None: fd.append(None); continue
        if not u['split']: fd.append(u['allowed'][0]); continue
        # Among the districts the unit came from, the one holding most of this face; a face beyond
        # all of them (where the sources disagree) goes to the nearest.
        best = max(u['allowed'], key=lambda i: gb[i].intersection(f).area)
        if gb[best].intersection(f).area < 0.3 * f.area:
            c = f.representative_point()
            best = min(u['allowed'], key=lambda i: gb[i].distance(c))
        fd.append(best)
    # Inside a cut unit, thin or tiny pieces (where the old line runs along the unit's edge) take
    # the district of the piece of the same unit they share most border with.
    ftree = STRtree(faces)
    for _ in range(6):
        groups = {}
        for k in range(len(faces)):
            if owner[k] is not None and units[owner[k]]['split']: groups.setdefault((owner[k], fd[k]), []).append(k)
        moved = 0
        for (ui, di), ks in groups.items():
            # The district's whole share of the unit goes if it is a sliver (under 0.15 km², under
            # ~140 m across everywhere, or under 3 % of the unit). Otherwise only its stray fragments
            # go: tiny or thin pieces apart from the main one; real pieces stay.
            whole = unary_union([faces[k] for k in ks])
            sliver = lambda q: km2(q) < 0.15 or q.buffer(-7).is_empty
            if sliver(whole) or whole.area < 0.03 * units[ui]['geom'].area: pieces = [whole]
            else: pieces = [q for q in polys_of(whole) if sliver(q)]
            for piece in pieces:
                pk = [k for k in ks if piece.contains(faces[k].representative_point())]
                best, bl = None, 0
                for k in pk:
                    for j in ftree.query(faces[k].buffer(0.5)):
                        if owner[j] != ui or fd[j] == di: continue
                        l = faces[k].boundary.intersection(faces[j].boundary).length
                        if l > bl: best, bl = fd[j], l
                if best is not None:
                    for k in pk: fd[k] = best
                    moved += 1
        if not moved: break
    return fd

# ---------------------------------------------------------------- neighbours and colours
def segments(rings):
    keys = set()
    for r in rings:
        for i in range(len(r)):
            a, b = r[i], r[(i + 1) % len(r)]
            if a != b: keys.add((a, b) if a < b else (b, a))
    return keys

def neighbours(items):
    segs = {it['c']: segments(parse_rings(it['d'])) for it in items}
    nb = {it['c']: set() for it in items}
    codes = [it['c'] for it in items]
    # Neighbours share a border at least ~30 m long; touching at a corner does not count.
    for i, a in enumerate(codes):
        for b in codes[i + 1:]:
            shared = segs[a] & segs[b]
            if sum(math.dist(p, q) for p, q in shared) >= 3: nb[a].add(b); nb[b].add(a)
    return nb

def label_point(g):
    poly = max(polys_of(g), key=lambda q: q.area)
    pt = polylabel(poly, tolerance=1.0)
    return [round(pt.x), round(pt.y)], round(2 * poly.boundary.distance(pt), 1)

# ---------------------------------------------------------------- the country: Vietnam 63 and 34
def load_country(vn63_html):
    """The owner's Vietnam 63 map: 63 provinces (district boundaries of OCHA ROAP and the Government
    of Viet Nam, 2020, merged into provinces), Hoàng Sa and Trường Sa at their true positions, the
    neighbouring countries (Natural Earth), and its names of seas, countries and capitals. All of it
    is in that app's Mercator units; returned in longitude and latitude."""
    h = Path(vn63_html).read_text(encoding='utf-8')
    V = json.loads(re.search(r'<script id="vn-data" type="application/json">(.*?)</script>', h, re.S).group(1))
    MP = V['meta']['proj']
    to_ll = lambda r: [(x / MP['s'] + MP['lon0'], imerc(MP['mtop'] - y / MP['s'])) for x, y in r]
    def geom(d):                                   # even-odd rings, as the apps fill them
        g = Polygon()
        for r in parse_rings(d):
            if len(r) >= 3: g = g.symmetric_difference(Polygon(to_ll(r)).buffer(0))
        return g.buffer(0)
    provs = [{**{k: p[k] for k in ('c', 'n', 'to', 'area', 'pop', 'city')}, 'll': geom(p['d'])} for p in V['provinces']]
    land = [geom(d) for d in V['land']]
    borders = [LineString(to_ll(r)) for r in parse_rings(V['borders']) if len(r) >= 2]
    deco = {k: [{'t': it['t'], 'big': bool(it.get('big')), 'll': to_ll([it['at']])[0]} for it in V['deco'].get(k, [])]
            for k in ('countries', 'water', 'capitals', 'islands')}
    assert len(provs) == 63 and len({p['to'] for p in provs}) == 34
    return provs, land, borders, deco

def set_window(provs):
    """The drawn window: Vietnam with Hoàng Sa and Trường Sa, and ~650 km around (the mist is solid
    farther out). Fixes ORIGIN so that the window starts at (0, 0)."""
    ORIGIN[0] = ORIGIN[1] = 0.0
    x0, y0, x1, y1 = proj(unary_union([p['ll'] for p in provs])).bounds
    m = 65000
    ORIGIN[0], ORIGIN[1] = x0 - m, y0 - m
    return box(0, 0, x1 - x0 + 2 * m, y1 - y0 + 2 * m)

def fit_country(provs, region, old_geoms, land):
    """The region's own outline (the city and the four provinces around it, 10 to 30 m) replaces the
    coarse one (0.7 km) of the twelve old provinces it was made from. Neighbours, and the neighbouring
    countries' land, give up what overlaps it and take in the gaps up to it; a gap that touches no
    neighbour is sea. Returns the fitted land."""
    old = set(old_geoms)
    coarse = unary_union([p['geom'] for p in provs if p['c'] in old]).buffer(0)
    near = [p for p in provs if p['c'] not in old and p['geom'].distance(region) < 3000]
    for p in near: p['geom'] = p['geom'].difference(region).buffer(0)
    land = land.difference(region).buffer(0)
    nland = {'c': 'land', 'geom': land}
    others = unary_union([p['geom'] for p in provs if p['c'] not in old] + [land])
    gap = coarse.difference(region).difference(others).buffer(0)
    given = sea = 0.0
    for q in polys_of(gap):
        best, bl = None, 0
        for p in near + [nland]:
            l = q.buffer(1).intersection(p['geom'].boundary).length
            if l > bl: best, bl = p, l
        if best is not None and bl > 50:           # at least 500 m of border with that neighbour
            best['geom'] = unary_union([best['geom'], q]).buffer(0); given += km2(q)
        else: sea += km2(q)
    for p in provs:
        if p['c'] in old: p['geom'] = old_geoms[p['c']]
    print(f'country: the region fitted in; {given:.1f} km² of gap given to {len(near)} neighbouring provinces and the land '
          f'beyond the border, {sea:.1f} km² left as sea')
    return nland['geom']

# English, with Vietnamese names: the type follows the name ("Đồng Nai Province", "Bàn Cờ Ward"), as in
# the English the Vietnamese government uses; numbered units put it first ("District 1", "Ward 5").
def english_old_unit(full):
    m = re.match(r'^(Phường|Xã|Thị trấn|Huyện|Quận|Thành phố|Thị xã) (.+)$', full)
    if not m: return full
    kind, name = m.groups()
    word = {'Phường': 'Ward', 'Xã': 'Commune', 'Thị trấn': 'Township', 'Huyện': 'District', 'Quận': 'District',
            'Thành phố': 'City', 'Thị xã': 'Town'}[kind]
    return f'{word} {name}' if name.isdigit() else f'{name} {word}'

PROVINCE_NOTES = {
    '46': 'Thừa Thiên Huế Province until 31 December 2024; a centrally run city from 1 January 2025 (Resolution 175/2024/QH15).',
    '01': 'The capital. Took in Hà Tây Province, Mê Linh District and four communes of Lương Sơn in 2008 (Resolution 15/2008/QH12).',
}
P34_NOTES = {
    # Dates as the database's release table gives them ("effect from").
    '22': 'A centrally run city since 1 September 2026 (Resolution 36/2026/QH16), as listed in the Vietnamese Provinces Database 5.2.0.',
    '24': 'A centrally run city since 20 September 2026 (Resolution 39/2026/QH16), as listed in the Vietnamese Provinces Database 5.2.0.',
    '75': 'A centrally run city since 30 April 2026 (Resolution 30/2026/QH16), as listed in the Vietnamese Provinces Database 5.2.0.',
}

def group34(provs, db):
    """The 34 provinces and cities of 1 July 2025 (Resolution 202/2025/QH15) are whole old provinces
    joined; their areas and present status come from the Vietnamese Provinces Database 5.2.0."""
    import unicodedata
    bare = lambda s: ''.join(ch for ch in unicodedata.normalize('NFD', s.lower()) if unicodedata.category(ch) != 'Mn').replace('đ', 'd')
    full = json.load(open(Path(db) / 'json/full_json_generated_data_vn_units.json', encoding='utf-8'))
    by_name = {bare(x['Name']): x for x in full}
    area = {}
    for f in glob.glob(str(Path(db) / 'json/geojson/*/*.geojson')):
        if '/wards/' in f: continue
        g, pr = load_feature(f); area[pr['code']] = pr['areaKm2']
    groups = {}
    for p in provs:
        name = re.sub(r' (province|city|City)$', '', p['to'])
        x = by_name[bare(name)]
        p['g'] = x['Code']
        groups.setdefault(x['Code'], {'c': x['Code'], 'n': name, 'kind': 'city' if x['AdministrativeUnitShortName'] == 'Thành phố' else 'province',
                                      'area': area[x['Code']], 'members': []})['members'].append(p['c'])
    assert len(groups) == 34 and abs(sum(g['area'] for g in groups.values()) - 331325.62) < 1, sum(g['area'] for g in groups.values())
    return groups

# ---------------------------------------------------------------- colours, checked as in the jade range
# ΔE is the distance in OKLab; 0.045 is the floor for any two units that touch, in normal vision and
# in protan and deutan colour-blind vision (Machado et al. 2009, severity 1).
JADE = {'light': ['#c8ead0', '#afe1df', '#b4d9bc', '#9bd0cd', '#a2c7aa', '#89bebc', '#91b699', '#7aadaa'],
        'dark': ['#53725b', '#3d6a68', '#416149', '#295957', '#315039', '#1a4846', '#22402a', '#093837']}
DE_MIN = 0.045
CVD = {'protan': [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
       'deutan': [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.011820, 0.042940, 0.968881]]}
def _lin(c): c /= 255; return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
def _srgb(c): c = min(1, max(0, c)); return round(255 * (12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055))
def _oklab(r, g, b):
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s, 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)
def lab_of(hexc, vision='normal'):
    r, g, b = (_lin(int(hexc[i:i + 2], 16)) for i in (1, 3, 5))
    if vision != 'normal':
        M = CVD[vision]; r, g, b = (max(0.0, M[i][0] * r + M[i][1] * g + M[i][2] * b) for i in range(3))
    return _oklab(r, g, b)
def dE(a, b, vision='normal'): return math.dist(lab_of(a, vision), lab_of(b, vision))
def dE_all(a, b): return min(dE(a, b, v) for v in ('normal', 'protan', 'deutan'))
def oklch(L, C, h):
    a, b = C * math.cos(math.radians(h)), C * math.sin(math.radians(h))
    l, m, s = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3, (L - 0.1055613458 * a - 0.0638541728 * b) ** 3, (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    rgb = (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
           -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)
    return '#' + ''.join(f'{_srgb(c):02x}' for c in rgb)

def jade_tones(codes, nb):
    """One of the eight jade tones per province, so that neighbours look as different as the tones
    allow (normal and colour-blind, both themes), spreading the tones' use."""
    pair = [[min(dE_all(JADE[th][a], JADE[th][b]) for th in JADE) if a != b else 0 for b in range(8)] for a in range(8)]
    use = [0] * 8; tone = {}
    for c in sorted(codes, key=lambda c: -len(nb[c])):
        near = [tone[n] for n in nb[c] if n in tone]
        t = max(range(8), key=lambda k: (min([pair[k][n] for n in near] or [1]), -use[k]))
        tone[c] = t; use[t] += 1
    low = min([pair[tone[a]][tone[b]] for a in tone for b in nb[a] if b in tone] or [1])
    return tone, low

# Light, quiet tints, as on a modern street map and near the Atlat tones of Map Learning (lightness
# 0.85–0.93): five shades per hue, 0.03 apart, so that the wards of one former district read as one
# family and the white seams between them do the separating.
THEMES = {'light': {'L': [0.95, 0.92, 0.89, 0.86, 0.83, 0.80], 'C': 0.06}, 'dark': {'L': [0.47, 0.435, 0.40, 0.365, 0.33, 0.295], 'C': 0.055}}
# The city's units use the first five shades; the provinces around, whose wards sit in bigger clusters, all six.
HUES = list(range(0, 360, 20))                     # eighteen hues to choose from
def option_colour(h, s, th): return oklch(THEMES[th]['L'][s], THEMES[th]['C'], h + (5 if s % 2 else -5))
DE_IN = 0.025      # the floor between wards of one former district (close shades of its hue)
HUE_GAP = 40       # neighbouring former districts at least this far apart in hue (degrees)
# The grey of the units left out of focus (--grey-unit in index.html): darker than every fill, so that
# it stays at least DE_MIN from all of them, colour-blind vision included.
GREY = {'light': '#abaeb1', 'dark': '#1f2224'}
_LAB = {}
def _labs(hexc):
    if hexc not in _LAB: _LAB[hexc] = [lab_of(hexc, v) for v in ('normal', 'protan', 'deutan')]
    return _LAB[hexc]
def _de(a, b): return min(math.dist(x, y) for x, y in zip(_labs(a), _labs(b)))
OPTS = [(h, s) for h in HUES for s in range(5)]
def _tables(tones_light, tones_dark):
    """ΔE between every pair of options, and between every option and every jade tone: the smaller of
    the two themes and of the three kinds of vision."""
    T = {(a, b): min(_de(option_colour(*a, th), option_colour(*b, th)) for th in THEMES) for a in OPTS for b in OPTS}
    E = {(a, t): min(_de(option_colour(*a, 'light'), JADE['light'][t]), _de(option_colour(*a, 'dark'), JADE['dark'][t])) for a in OPTS for t in range(8)}
    return T, E

def city_colours(items, group_of, edges, families):
    """items: the city's units (dicts with c, nb). With families, the units of one former district share
    its hue and differ in shade; without, each unit has its own hue and shade. edges: code → jade tones
    of the provinces it touches. Each touching pair has a floor: DE_IN inside one family, DE_MIN across
    families and against the provinces. Maximises the smallest ΔE as a share of its floor (then the
    number of pairs under their floor), by repeatedly improving the worst pair."""
    import random
    rnd = random.Random(7)
    T, E = _tables(None, None)
    by = {u['c']: u for u in items}
    pairs = sorted({tuple(sorted((u['c'], c))) for u in items for c in u['nb']})
    hue = {}; shade = {}
    G = sorted({group_of(u) for u in items})
    gnb = {g: set() for g in G}
    for a, b in pairs:
        if group_of(by[a]) != group_of(by[b]): gnb[group_of(by[a])].add(group_of(by[b])); gnb[group_of(by[b])].add(group_of(by[a]))
    for g in sorted(G, key=lambda g: -len(gnb[g])):          # first guess: neighbouring families far apart
        near = [hue[n] for n in gnb[g] if n in hue]
        hue[g] = max(HUES, key=lambda h: (min([T[((h, 0), (n, 0))] for n in near] or [1]), -sum(1 for v in hue.values() if v == h)))
    for u in sorted(items, key=lambda u: -len(u['nb'])):
        same = {shade[c] for c in u['nb'] if c in shade and group_of(by[c]) == group_of(u)}
        shade[u['c']] = next((s for s in range(5) if s not in same), 0)
    opt = lambda c: (hue[group_of(by[c])], shade[c])
    floor = {(a, b): DE_IN if families and group_of(by[a]) == group_of(by[b]) else DE_MIN for a, b in pairs}
    # Neighbouring families (former districts, or with the districts the districts themselves) differ in
    # hue by at least HUE_GAP, so a family reads as its own colour and not as a lighter or darker
    # neighbour. This comes first; the ΔE floors after it.
    hgap = lambda a, b: min(abs(a - b) % 360, 360 - abs(a - b) % 360)
    border = {}
    for a, b in pairs:
        ga, gb = group_of(by[a]), group_of(by[b])
        if ga != gb: border.setdefault(tuple(sorted((ga, gb))), (a, b))
    clashes = lambda: [ab for (ga, gb), ab in border.items() if hgap(hue[ga], hue[gb]) < HUE_GAP]
    def vals():
        return [(T[(opt(a), opt(b))], floor[(a, b)], a, b) for a, b in pairs] + [(E[(opt(c), t)], DE_MIN, c, None) for c in edges for t in edges[c]]
    def score():
        v = vals()
        return (-len(clashes()), min(x / f for x, f, _, _ in v), -sum(x < f for x, f, _, _ in v), -sum(max(0, f - x) / f for x, f, _, _ in v))
    def worst():
        return [(0, a, b) for a, b in clashes()[:3]] + sorted((x / f, a, b) for x, f, a, b in vals())[:6]
    def climb(best):
        for it in range(400):
            moved = False
            for _, a, b in worst():
                cands = []
                for c in (a, b):
                    if c is None: continue
                    g = group_of(by[c])
                    same = {shade[n] for n in by[c]['nb'] if group_of(by[n]) == g}
                    cands += [('s', c, s) for s in range(5) if s != shade[c] and s not in same]
                    cands += [('h', g, h) for h in HUES if h != hue[g]]
                rnd.shuffle(cands)
                for kind, key, val in cands:
                    old = (shade if kind == 's' else hue)[key]
                    (shade if kind == 's' else hue)[key] = val
                    sc = score()
                    if sc > best: best = sc; moved = True; break
                    (shade if kind == 's' else hue)[key] = old
                if moved: break
            if not moved: return best
        return best
    best = climb(score())
    # When stuck, shake: give a few families near the worst pair a random hue, climb again, and keep
    # the result only if it is better.
    for kick in range(60):
        if best[0] == 0 and best[1] >= 1.12: break
        saved = (dict(hue), dict(shade))
        _, a, b = worst()[0]
        for g in rnd.sample(sorted({group_of(by[a])} | gnb[group_of(by[a])]), k=min(2, 1 + len(gnb[group_of(by[a])]))):
            hue[g] = rnd.choice(HUES)
        trial = climb(score())
        if trial > best: best = trial
        else: hue, shade = saved
    for u in items:
        u['cl'], u['cd'] = option_colour(*opt(u['c']), 'light'), option_colour(*opt(u['c']), 'dark')
    v = vals()
    low = lambda f: min([x for x, g, _, _ in v if g == f] or [None])
    return best, len(set(hue.values())), low(DE_IN), low(DE_MIN), sum(x < f for x, f, _, _ in v) + len(clashes())


# The plain land around the region (--other in index.html; the app is light only, the dark is for the
# checks): the provinces beyond the four, and the neighbouring countries.
PLAIN = {'light': '#ebe5d6', 'dark': '#2e2b25'}
def _hue_of(hexc):
    L, a, b = lab_of(hexc)
    return math.degrees(math.atan2(b, a)) % 360

def local_colours(items, group_of, families, nbs, fixed, plain, rounds=400, kicks=150):
    """Colours for the units around the city, fitted to the city's, which stay as they are.
    items: dicts with c; nbs: code → neighbour codes (items or fixed); fixed: code → (light, dark,
    family key); plain: codes that touch the plain land. Floors as in city_colours: DE_IN inside one
    family, DE_MIN across families, against the city's units and against the plain land; neighbouring
    families at least HUE_GAP apart in hue. Returns the smallest ΔE of each kind and the pairs under
    their floor."""
    import random
    rnd = random.Random(11)
    NS = 6
    _T = {}
    def tval(a, b):
        k = (a, b) if a <= b else (b, a)
        if k not in _T: _T[k] = min(_de(option_colour(*a, th), option_colour(*b, th)) for th in THEMES)
        return _T[k]
    by = {u['c']: u for u in items}
    fam = lambda c: group_of(by[c]) if c in by else ('fixed', fixed[c][2])
    cache = {}
    def de_fixed(o, hexes):
        k = (o, hexes)
        if k not in cache: cache[k] = min(_de(option_colour(*o, 'light'), hexes[0]), _de(option_colour(*o, 'dark'), hexes[1]))
        return cache[k]
    fhue = {}
    for c, (cl, cd, key) in fixed.items(): fhue.setdefault(('fixed', key), _hue_of(cl))
    pairs = sorted({tuple(sorted((u['c'], n))) for u in items for n in nbs[u['c']] if n in by or n in fixed})
    G = sorted({group_of(u) for u in items}, key=str)
    gnb = {g: set() for g in G}
    for a, b in pairs:
        fa, fb = fam(a), fam(b)
        if fa != fb:
            if fa in gnb: gnb[fa].add(fb)
            if fb in gnb: gnb[fb].add(fa)
    hue, shade = {}, {}
    hgap = lambda a, b: min(abs(a - b) % 360, 360 - abs(a - b) % 360)
    huev = lambda f: fhue[f] if f in fhue else hue.get(f)
    for g in sorted(G, key=lambda g: -len(gnb[g])):
        near = [huev(n) for n in gnb[g] if huev(n) is not None]
        hue[g] = max(HUES, key=lambda h: (min([hgap(h, n) for n in near] or [180]), -sum(1 for v in hue.values() if v == h)))
    opt = lambda c: (hue[group_of(by[c])], shade[c])
    for u in sorted(items, key=lambda u: -len(nbs[u['c']])):
        same = {shade[n] for n in nbs[u['c']] if n in shade and fam(n) == group_of(u)}
        free = [s for s in range(NS) if s not in same] or list(range(NS))
        shade[u['c']] = free[0]
    def val(a, b):
        f = DE_IN if families and fam(a) == fam(b) else DE_MIN
        if a in by and b in by: x = tval(opt(a), opt(b))
        else:
            o, h = (opt(a), fixed[b]) if a in by else (opt(b), fixed[a])
            x = de_fixed(o, (h[0], h[1]))
        return x, f
    border = {}
    for a, b in pairs:
        fa, fb = fam(a), fam(b)
        if fa != fb and (fa in hue or fb in hue): border.setdefault(tuple(sorted((fa, fb), key=str)), (a, b))
    clashes = lambda: [ab for (fa, fb), ab in border.items() if hgap(huev(fa), huev(fb)) < HUE_GAP]
    pl, gy = (PLAIN['light'], PLAIN['dark']), (GREY['light'], GREY['dark'])
    def vals():     # every unit also stays apart from the grey that units out of focus turn
        v = [(*val(a, b), a, b) for a, b in pairs]
        return (v + [(de_fixed(opt(c), pl), DE_MIN, c, None) for c in plain]
                + [(de_fixed(opt(c), gy), DE_MIN, c, None) for c in by])
    def score():
        v = vals()
        return (-len(clashes()), min(x / f for x, f, _, _ in v), -sum(x < f for x, f, _, _ in v))
    def worst():
        return [(0, a, b) for a, b in clashes()[:3]] + sorted((x / f, a, b) for x, f, a, b in vals())[:6]
    def climb(best):
        for it in range(rounds):
            moved = False
            for _, a, b in worst():
                cands = []
                for c in (a, b):
                    if c is None or c not in by: continue
                    g = group_of(by[c])
                    same = {shade[n] for n in nbs[c] if n in by and group_of(by[n]) == g}
                    cands += [('s', c, s) for s in range(NS) if s != shade[c] and s not in same]
                    cands += [('h', g, h) for h in HUES if h != hue[g]]
                rnd.shuffle(cands)
                for kind, key, v in cands:
                    d = shade if kind == 's' else hue
                    old = d[key]; d[key] = v
                    sc = score()
                    if sc > best: best = sc; moved = True; break
                    d[key] = old
                if moved: break
            if not moved: return best
        return best
    best = climb(score())
    # When stuck, shake: give the families at the worst pair and their neighbours random hues, climb
    # again, and keep the result only if it is better.
    for kick in range(kicks):
        if best[0] == 0 and best[1] >= 1.02: break
        saved = (dict(hue), dict(shade))
        _, a, b = worst()[0]
        fs = sorted({group_of(by[c]) for c in (a, b) if c in by}, key=str)
        if not fs: break
        g0 = fs[0]
        for g in rnd.sample(sorted({g0} | {n for n in gnb[g0] if n in hue}, key=str), k=min(2, 1 + len([n for n in gnb[g0] if n in hue]))):
            hue[g] = rnd.choice(HUES)
        trial = climb(score())
        if trial > best: best = trial
        else: hue, shade = saved
    for u in items:
        u['cl'], u['cd'] = option_colour(*opt(u['c']), 'light'), option_colour(*opt(u['c']), 'dark')
    v = vals()
    low = lambda f: min([x for x, g, _, _ in v if g == f] or [None])
    return low(DE_IN), low(DE_MIN), sum(x < f for x, f, _, _ in v) + len(clashes())

# ---------------------------------------------------------------- main
def main(db, adm2, mapping_dir, vn63, out_json=None):
    # The country first: it fixes the drawn window, and with it the origin of every coordinate.
    provs, land_ll, borders_ll, deco_ll = load_country(vn63)
    ext = set_window(provs)
    for p in provs: p['geom'] = clean(proj(p['ll']))
    print(f'window: {ext.bounds[2] / 100:.0f} km × {ext.bounds[3] / 100:.0f} km')

    units = load_units(db)
    load_mapping(mapping_dir, units)
    dists = load_districts(adm2, units)
    print(f'former districts: {len(dists)}; by former province: ' +
          ', '.join(f"{pr['short']} {sum(d['prov'] == i for d in dists)}" for i, pr in enumerate(PROVINCES)))
    assert [sum(d['prov'] == i for d in dists) for i in range(len(PROVINCES))] == [22, 9, 7, 11, 8, 10, 11, 11, 9, 15, 12, 11]
    region0 = unary_union([u['geom'] for u in units]).buffer(0)

    # 1–2. Faces of one network (the city and the four provinces together, so that they share every
    # edge), with the old district lines added inside the units they cut.
    cuts = assign_districts(units, dists)
    split = [u for u in units if u['split']]
    print(f'units cut by a former district line: {len(split)}')
    faces, owner = rebuild_faces(units, cuts)
    fd = district_of_faces(units, dists, faces, owner)

    # Atoms: one piece per (unit, district). They tile the region exactly, so they simplify as one
    # coverage: all at 10 m, then the provinces' pieces again at TOLERANCE_MORE with their outer edges
    # held, so the edge they share with the city does not move.
    atoms = {}
    for k, f in enumerate(faces):
        if owner[k] is None: continue
        atoms.setdefault((owner[k], fd[k]), []).append(f)
    keys = list(atoms)
    geoms = [unary_union(atoms[k]).buffer(0) for k in keys]
    assert shapely.coverage_is_valid(geoms), 'atoms do not form a coverage'
    print(f'atoms: {len(geoms)}; vertices before {int(shapely.get_num_coordinates(geoms).sum()):,}')
    simp = list(shapely.coverage_simplify(geoms, tolerance=TOLERANCE))
    more = [n for n, (ui, di) in enumerate(keys) if units[ui]['p34'] != '79']
    s2 = list(shapely.coverage_simplify([simp[n] for n in more], tolerance=TOLERANCE_MORE, simplify_boundary=False))
    for n, g in zip(more, s2): simp[n] = g
    assert shapely.coverage_is_valid(simp), 'the simplified pieces do not form a coverage'
    print(f'vertices after {int(shapely.get_num_coordinates(simp).sum()):,} (the city at {TOLERANCE * 10:.0f} m, '
          f'the provinces around at {TOLERANCE_MORE * 10:.0f} m)')
    # Specks: a piece under ~500 m² that touches another atom (a sliver from a hairline gap in the
    # source, cut off by the simplification) joins the atom it shares most border with. Islets in
    # the sea touch nothing and stay.
    speck = 500 / M_PER_UNIT ** 2
    pieces = [(a, q) for a, g in enumerate(simp) for q in polys_of(g)]
    ptree = STRtree([q for _, q in pieces])
    goes = {}
    for n, (a, q) in enumerate(pieces):
        if q.area >= speck: continue
        best, bl = None, 0
        for m in ptree.query(q.buffer(0.5)):
            b, r = pieces[m]
            if m == n or b == a: continue
            l = q.boundary.intersection(r.boundary).length
            if l > bl: best, bl = b, l
        if best is not None: goes[n] = best
    if goes:
        simp = [unary_union([q for n, (a, q) in enumerate(pieces) if goes.get(n, a) == t]).buffer(0) for t in range(len(simp))]
    print(f'specks moved to the neighbour they touch: {len(goes)}')

    # Units and districts from their atoms.
    by_unit, by_dist = {}, {}
    for (ui, di), g in zip(keys, simp):
        by_unit.setdefault(ui, []).append(g); by_dist.setdefault(di, []).append(g)
    for ui, u in enumerate(units):
        u['final'] = unary_union(by_unit[ui]).buffer(0)
        parts = [(km2(g), di) for (uj, di), g in zip(keys, simp) if uj == ui]
        tot = sum(a for a, _ in parts)
        u['parts'] = sorted(((a / tot, di) for a, di in parts), reverse=True)
        u['dist'] = u['parts'][0][1]
    for di, d in enumerate(dists):
        d['final'] = unary_union(by_dist.get(di, [])).buffer(0)
        d['area'] = km2(d['final'])
        d['dev'] = d['area'] / km2(d['gb'].intersection(region0)) - 1
    cityu = [u for u in units if u['p34'] == '79']
    city = unary_union([u['final'] for u in cityu]).buffer(0)
    region = unary_union([u['final'] for u in units]).buffer(0)
    p34geom = {p: unary_union([u['final'] for u in units if u['p34'] == p]).buffer(0) for p in P34_DIRS}

    name_of = {i: d['n'] for i, d in enumerate(dists)}
    for u in units:
        drawn = [di for _, di in u['parts']]
        u['minor'] = [i for i in u['allowed'] if i not in drawn]
        if u['split'] and u['minor']:
            print('  cut:', u['full'], ' / '.join(f"{name_of[di]} {s:.0%}" for s, di in u['parts']),
                  '| no piece drawn for ' + ', '.join(name_of[i] for i in u['minor']))
    for d in dists:
        if abs(d['dev']) > 0.05: print(f"  district area vs geoBoundaries: {d['n']} ({PROVINCES[d['prov']]['short']}) {d['dev']:+.1%}")
    # Each province: its official area against the wards' listed areas and their drawn area.
    for p, folder in P34_DIRS.items():
        if p == '79': continue
        _, pr = load_feature(Path(db) / f'json/geojson/{folder}/{folder}.geojson')
        off = float(pr['areaKm2']); listed = sum(float(u['areaOfficial']) for u in units if u['p34'] == p); drawn = km2(p34geom[p])
        flag = '  <- over 1 %' if abs(drawn / off - 1) > 0.01 or abs(listed / off - 1) > 0.01 else ''
        print(f'  area {P34_NAME[p]}: official {off:,.1f} km², wards listed {listed:,.1f} ({listed / off - 1:+.2%}), drawn {drawn:,.1f} ({drawn / off - 1:+.2%}){flag}')

    # Order: the former districts as listed above (the national code list), units by their code.
    dorder = list(range(len(dists)))
    for n, di in enumerate(dorder, 1): dists[di]['stt'] = n
    uorder = sorted(range(len(units)), key=lambda i: (dists[units[i]['dist']]['stt'], units[i]['code']))
    for n, ui in enumerate(uorder, 1): units[ui]['stt'] = n

    cd = next(u for u in units if u['type'] == 'đặc khu')
    mainland = city.difference(cd['final'].buffer(100))
    to_box = lambda b: [round(b[0]), round(b[1]), round(b[2] - b[0]), round(b[3] - b[1])]

    # 3. Encode both levels, with English names: Vietnamese name, English type.
    def facts(g):
        d = encode(rings_of(g))
        rings = parse_rings(d)
        main = max(rings, key=ring_area)
        lab, sz = label_point(g)
        return {'d': d, 'box': bbox(main), 'lab': lab, 'sz': sz}
    WORD = {'phường': 'Ward', 'xã': 'Commune', 'đặc khu': 'Special Zone'}
    W = []
    for ui in uorder:
        u = units[ui]
        it = {'c': u['code'], 'n': u['name'], 'full': f"{u['name']} {WORD[u['type']]}", 'vi': u['full'], 'type': u['type'], 'stt': u['stt'],
              'r': dists[u['dist']]['stt'] - 1, 'area': u['areaOfficial'], 'areaMap': round(km2(u['final']), 2),
              'parts': [[dists[di]['id'], max(1, round(s * 100))] for s, di in u['parts']] + [[dists[i]['id'], 0] for i in u['minor']],
              'src': [[english_old_unit(old), did, part] for old, did, part in u['src']], **facts(u['final'])}
        if u['p34'] != '79': it['p'] = u['p34']
        W.append(it)
    def d_names(d):
        if d['n'].startswith('Quận '): return d['n'].replace('Quận', 'District'), d['n'].replace('Quận', 'District'), d['n']
        en = {'quận': 'District', 'huyện': 'District', 'thành phố': 'City', 'thị xã': 'Town'}[d['type']]
        vi = {'quận': 'Quận', 'huyện': 'Huyện', 'thành phố': 'Thành phố', 'thị xã': 'Thị xã'}[d['type']]
        return d['n'], f"{d['n']} {en}", f"{vi} {d['n']}"
    Dl = []
    for di in dorder:
        d = dists[di]
        share = lambda u: next((s for s, dj in u['parts'] if dj == di), 0)
        wards = sorted((u['stt'], u['code'], share(u)) for u in units if di in u['allowed'])
        n, full, vi = d_names(d)
        it = {'c': d['id'], 'n': n, 'full': full, 'vi': vi, 'type': d['type'], 'stt': d['stt'], 'r': d['prov'], 'area': round(d['area'], 1),
              'wards': [[c, max(1, round(s * 100)) if s else 0] for _, c, s in wards], 'note': D_NOTES.get(d['id'], ''),
              **facts(d['final'])}
        if d['prov'] >= 3: it.update({'p': PROVINCES[d['prov']]['code'], 'p34': PROVINCES[d['prov']]['p34']})
        Dl.append(it)
    for it in W + Dl:
        if it['c'] in (cd['code'], 'cdao'): it['far'] = True
        it['a'] = it.get('p34') or it.get('p') or '79'     # the area of today: the city or one of the four provinces
    isc = lambda it: 'p' not in it                    # one of the city's own units
    for level in (W, Dl):
        nb = neighbours(level)
        by = {it['c']: it for it in level}
        for it in level:
            alln = sorted(nb[it['c']], key=lambda c: by[c]['stt'])
            if isc(it):     # the city's units keep the city's neighbours; those across its edge go apart
                it['nb'] = [c for c in alln if isc(by[c])]
                x = [c for c in alln if not isc(by[c])]
                if x: it['nbx'] = x
            else: it['nb'] = alln
    def norm(s):
        s = s.lower().replace('đ', 'd')
        s = ''.join(ch for ch in unicodedata.normalize('NFD', s) if unicodedata.category(ch) != 'Mn')
        return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9 ]+', ' ', s)).strip()
    for level in (W, Dl):
        ns = [norm(it['n']) for it in level if isc(it)]
        dup = sorted({n for n in ns if ns.count(n) > 1})
        if dup: print('  same name without tone marks, in the city (typed bare, the app accepts the one asked about):', dup)

    def group_box(items):
        bs = [it['box'] for it in items]
        x0 = min(b[0] for b in bs); y0 = min(b[1] for b in bs)
        x1 = max(b[0] + b[2] for b in bs); y1 = max(b[1] + b[3] for b in bs)
        return [x0, y0, x1 - x0, y1 - y0]
    wgroups = []
    for di in dorder:
        d = dists[di]
        items = [it for it in W if it['r'] == d['stt'] - 1]
        far = [it for it in items if not it.get('far')] or items
        lab, sz = label_point(unary_union([units[ui]['final'] for ui in range(len(units)) if units[ui]['dist'] == di]))
        wgroups.append({'id': d['id'], 'num': str(d['stt']), 'n': Dl[di]['n'], 'type': d['type'], 'prov': d['prov'],
                        'a': PROVINCES[d['prov']]['p34'], 'bbox': group_box(far), 'lab': lab, 'sz': sz})
    dgroups, old_geoms = [], {}
    for pi, pr in enumerate(PROVINCES):
        items = [it for it in Dl if it['r'] == pi]
        geom = unary_union([dists[di]['final'] for di in range(len(dists)) if dists[di]['prov'] == pi]).buffer(0)
        old_geoms[pr['code']] = geom
        far = [it for it in items if not it.get('far')] or items
        lab, sz = label_point(geom.difference(cd['final'].buffer(100)) if pi == 2 else geom)
        dgroups.append({**{k: pr[k] for k in ('num', 'en', 'short', 'label', 'code', 'p34')}, 'bbox': group_box(far), 'area': round(km2(geom), 1), 'lab': lab, 'sz': sz})

    # 4. The country: 63 provinces (until 30 June 2025) and the 34 they became (from 1 July 2025),
    # fitted to the region's outline (the city and the four provinces), and so are the neighbouring
    # countries (Cambodia, along Tây Ninh, Long An and Đồng Tháp).
    land_g = clean(proj(unary_union(land_ll)))
    land_g = fit_country(provs, region, old_geoms, land_g)
    g34 = group34(provs, db)
    NAME63 = {'79': 'Hồ Chí Minh', '77': 'Bà Rịa – Vũng Tàu', '46': 'Huế'}
    CAPITAL, CITY63 = '01', {'31', '48', '92', '79', '46'}
    P63 = []
    for p in provs:
        n = NAME63.get(p['c'], p['n'])
        kind = 'capital' if p['c'] == CAPITAL else 'city' if p['c'] in CITY63 else 'province'
        full = n if kind == 'capital' else f"{n} {'City' if kind == 'city' else 'Province'}"
        # The twelve provinces drawn by their own units (the city's three and the nine around it):
        # their outline here is only for taps and names, so it is kept coarse (200 m).
        g = p['geom'].simplify(20, preserve_topology=True) if p['c'] in old_geoms else p['geom']
        P63.append({'c': p['c'], 'n': n, 'full': full, 'kind': kind, 'area': p['area'], 'pop': p['pop'], 'g': p['g'],
                    'hcmc': p['c'] in old_geoms and PROVINCES[[q['code'] for q in PROVINCES].index(p['c'])]['p34'] == '79',
                    'units': p['c'] in old_geoms, 'note': PROVINCE_NOTES.get(p['c'], ''), **facts(g)})
    # Neighbours from the full shapes: the twelve are kept coarse above, and coarse edges no longer
    # coincide with their neighbours' edges.
    nb63 = neighbours([{'c': p['c'], 'd': encode(rings_of(q['geom']))} if p['units'] else p for p, q in zip(P63, provs)])
    for p in P63: p['nb'] = sorted(nb63[p['c']])
    P34 = []
    for code, g in sorted(g34.items()):
        geom = unary_union([p['geom'] for p in provs if p['g'] == code]).buffer(0)
        kind = 'capital' if code == '01' else g['kind']
        full = g['n'] if kind == 'capital' else f"{g['n']} {'City' if kind == 'city' else 'Province'}"
        lab, sz = label_point(geom)
        main = max(polys_of(geom), key=lambda q: q.area)
        q = {'c': code, 'n': g['n'], 'full': full, 'kind': kind, 'area': g['area'], 'members': sorted(g['members']),
             'hcmc': code == '79', 'note': P34_NOTES.get(code, ''), 'lab': lab, 'sz': sz, 'box': to_box(main.bounds)}
        if code in P34_DIRS and code != '79':
            q.update({'units': True, 'areaMap': round(km2(geom), 1)})
        P34.append(q)
    by63 = {p['c']: p for p in P63}
    for q in P34:
        q['nb'] = sorted({by63[n]['g'] for m in q['members'] for n in by63[m]['nb']} - {q['c']})
    t63, l63 = jade_tones([p['c'] for p in P63 if not p['hcmc']], {p['c']: [n for n in p['nb'] if not by63[n]['hcmc']] for p in P63})
    for p in P63: p['tone'] = t63.get(p['c'], -1)
    b34 = {q['c']: q for q in P34}
    t34, l34 = jade_tones([q['c'] for q in P34 if not q['hcmc']], {q['c']: [n for n in q['nb'] if not b34[n]['hcmc']] for q in P34})
    for q in P34: q['tone'] = t34.get(q['c'], -1)
    print(f'colours, provinces: closest neighbouring provinces ΔE {l63:.3f} (63) and {l34:.3f} (34), normal and colour-blind')

    # Colours. The city's own units first, as before, on their own; then the units around, fitted to
    # them: the wards of each province shades of one hue (its family), each district its own colour.
    Wc, Wm = [it for it in W if isc(it)], [it for it in W if not isc(it)]
    Dc, Dm = [it for it in Dl if isc(it)], [it for it in Dl if not isc(it)]
    _, fw, win, wout, wbad = city_colours(Wc, lambda u: u['r'], {}, True)
    _, _, _, dout, dbad = city_colours(Dc, lambda d: d['c'], {}, False)
    print(f'colours, city wards: {fw} hue families; closest pair inside a former district ΔE {win:.3f} (floor {DE_IN}), '
          f'across district lines {wout:.3f} (floor {DE_MIN}); pairs under their floor: {wbad}')
    print(f'colours, city districts: closest touching pair ΔE {dout:.3f}, pairs under {DE_MIN}: {dbad}')
    # Which units touch the plain land (the provinces beyond, and Cambodia).
    plain_g = unary_union([p['geom'] for p in provs if p['c'] not in old_geoms and p['g'] not in P34_DIRS] + [land_g]).buffer(0)
    reach = plain_g.buffer(3)
    def plain_of(level):
        return {it['c'] for it in level if (units_by.get(it['c']) or dist_by.get(it['c'])).boundary.intersection(reach).length >= 3}
    units_by = {u['code']: u['final'] for u in units}
    dist_by = {d['id']: d['final'] for d in dists}
    fixw = {it['c']: (it['cl'], it['cd'], it['r']) for it in Wc}
    fixd = {it['c']: (it['cl'], it['cd'], it['c']) for it in Dc}
    nbw = {it['c']: it['nb'] for it in Wm}
    nbd = {it['c']: it['nb'] for it in Dm}
    win2, wout2, wbad2 = local_colours(Wm, lambda u: ('p', u['r']), True, nbw, fixw, plain_of(Wm))
    _, dout2, dbad2 = local_colours(Dm, lambda d: d['c'], False, nbd, fixd, plain_of(Dm))
    print(f'colours, province wards: closest pair inside a former district ΔE {win2:.3f} (floor {DE_IN}), across district lines, '
          f'against the city and the plain land {wout2:.3f} (floor {DE_MIN}); pairs under their floor: {wbad2}')
    print(f'colours, province districts: closest pair ΔE {dout2:.3f}, pairs under {DE_MIN}: {dbad2}')
    if os.environ.get('LOOSE'): print('WARNING: colour pairs under their floor') if wbad or dbad or wbad2 or dbad2 else None
    else: assert wbad == dbad == wbad2 == dbad2 == 0, 'a colour pair is under its floor'
    hl = min(_de(u[k], '#ffd43b') for u in W + Dl for k in ('cl', 'cd'))
    gr = min(min(_de(u['cl'], GREY['light']), _de(u['cd'], GREY['dark'])) for u in W + Dl)   # units out of focus turn grey
    print(f'colours: the yellow of a selected unit is at least ΔE {hl:.3f} from every fill, the grey around a picked one {gr:.3f}')
    # Around Vietnam: neighbouring countries and their borders, inside the window. The land borders
    # along the region follow its outline.
    land = land_g.intersection(ext).simplify(3.0)
    land_polys = [encode(rings_of(q)) for q in polys_of(land) if q.area > 2e4]
    near_edge = region.boundary.buffer(300)
    bl = [proj(b).intersection(ext).difference(near_edge) for b in borders_ll]
    borders = [l for g in bl for l in lines_of(g)] + lines_of(shapely.line_merge(region.boundary.intersection(land_g.buffer(2))).simplify(3.0))
    # Names: seas, countries and capitals from Vietnam 63, kept if inside the window; the two
    # archipelagos; and the bay off Vũng Tàu, once zoomed in.
    inside = lambda pt: 0 < pt[0] < ext.bounds[2] and 0 < pt[1] < ext.bounds[3]
    pick = lambda items: [{'t': it['t'], 'at': P(*it['ll']), 'big': it['big']} for it in items if inside(P(*it['ll']))]
    def arch(code, lon_min, lat_max):
        g = next(p['geom'] for p in provs if p['c'] == code)
        isl = unary_union([q for q in polys_of(g) if q.representative_point().x > xy(lon_min, 12)[0] and q.representative_point().y > xy(108, lat_max)[1]])
        return to_box(isl.bounds)
    deco = {
        'countries': pick(deco_ll['countries']), 'water': pick(deco_ll['water']) + [{'t': 'Gành Rái Bay', 'at': P(107.02, 10.43), 'big': False, 'minK': 0.09}],
        'capitals': pick(deco_ll['capitals']), 'islands': pick(deco_ll['islands']),
        'archipelagos': [{'t': 'Hoàng Sa Archipelago', 'of': 'Đà Nẵng', 'box': arch('48', 110.5, 18)},
                         {'t': 'Trường Sa Archipelago', 'of': 'Khánh Hòa', 'box': arch('56', 110.5, 13)}],
        'grid': {'lon': list(range(96, 126)), 'lat': list(range(0, 31)), 'tropic': 23.4367},
    }
    for w in deco['water']:
        assert not region.contains(Point(w['at'])), w['t']
    vn_main = unary_union([p['geom'] for p in provs if p['c'] not in ('48', '56')] + [p['geom'].intersection(box(0, 0, xy(110, 12)[0], ext.bounds[3])) for p in provs if p['c'] in ('48', '56')])
    region_box = city.difference(cd['final'].buffer(100)).buffer(9000)
    out = {
        'meta': {
            'proj': {'lat0': LAT0, 'lon0': LON0, 'R': RADIUS, 'ox': ORIGIN[0], 'oy': ORIGIN[1]}, 'm_per_unit': M_PER_UNIT,
            'extent': to_box(ext.bounds), 'mainland_bbox': to_box(mainland.bounds), 'territory_bbox': to_box(city.bounds),
            'cd_box': W[[it['c'] for it in W].index(cd['code'])]['box'], 'region_bbox': to_box(region_box.bounds),
            'more_bbox': to_box(region.bounds),
            'country_bbox': to_box(vn_main.bounds), 'vn_bbox': to_box(unary_union([p['geom'] for p in provs]).bounds),
            'built': date.today().isoformat(), 'area_official': round(sum(float(u['areaOfficial']) for u in cityu), 2),
            'area_city': 6772.59, 'area_vietnam': round(sum(g['area'] for g in g34.values()), 2), 'area_map': round(km2(city), 1),
            'jade': JADE,
        },
        'outline': encode(rings_of(city)),
        'w': {'units': sorted(W, key=lambda u: u['stt']), 'groups': wgroups},
        'd': {'units': sorted(Dl, key=lambda u: u['stt']), 'groups': dgroups},
        'areas': [{'c': c, 'n': P34_NAME[c]} for c in P34_DIRS],
        'p63': P63, 'p34': P34,
        'land': land_polys, 'borders': encode_lines(borders),
        'deco': deco,
    }
    assert len(Wc) == 168 and len(Wm) == 417 and len(Dc) == 38 and len(Dm) == 98, (len(Wc), len(Wm), len(Dc), len(Dm))
    assert [u['stt'] for u in out['w']['units']] == list(range(1, 586)) and [d['stt'] for d in out['d']['units']] == list(range(1, 137))
    assert len(wgroups) == 136 and len(dgroups) == 12
    for level in (W, Dl):            # one list of neighbours, the city's edge no longer splits it
        by = {it['c']: it for it in level}
        for it in level:
            if 'nbx' in it: it['nb'] = sorted(it['nb'] + it.pop('nbx'), key=lambda c: by[c]['stt'])
    print(f'units: wards {len(Wc)} + {len(Wm)} = {len(W)}; districts {len(Dc)} + {len(Dm)} = {len(Dl)}')
    blob = json.dumps(out, ensure_ascii=False, separators=(',', ':'))
    if out_json:
        Path(out_json).write_text(blob, encoding='utf-8')
    else:
        html = INDEX.read_text(encoding='utf-8')
        new, n = re.subn(r'(<script id="map-data" type="application/json">).*?(</script>)',
                         lambda m: m.group(1) + blob + m.group(2), html, count=1, flags=re.S)
        assert n == 1
        INDEX.write_text(new, encoding='utf-8')
    sz = lambda x: len(json.dumps(x, ensure_ascii=False, separators=(',', ':')).encode())
    print(f"wrote {len(blob.encode()):,} bytes{' to ' + out_json if out_json else ''}: city wards {sz(Wc):,} (outlines {sum(len(u['d']) for u in Wc):,}), "
          f"province wards {sz(Wm):,} (outlines {sum(len(u['d']) for u in Wm):,}), city districts {sz(Dc):,}, province districts {sz(Dm):,}, "
          f"p63 {sz(P63):,}, p34 {sz(P34):,}, land {sum(map(len, land_polys)):,}, borders {len(out['borders']):,}, outline {len(out['outline']):,}")
    print(f'area: city wards listed {out["meta"]["area_official"]} km², city on the map {out["meta"]["area_map"]} km², Vietnam {out["meta"]["area_vietnam"]} km²')

if __name__ == '__main__':
    if len(sys.argv) not in (5, 6): sys.exit(__doc__)
    main(*sys.argv[1:])
