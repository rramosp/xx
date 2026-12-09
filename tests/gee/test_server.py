"""Tests for geostars.gee.mcp.server package.

Because server/__init__.py calls setup_gee() at module level, we must
mock GEE authentication before the first import.  The ``server`` fixture
handles this.

After the decomposition into server/, patch targets must reference the
submodule where the name is actually looked up at runtime:
- ``helpers.ee`` for _build_region, _build_collection, etc.
- ``tools_analysis.ee`` for analysis tool functions
- ``tools_catalogue.requests`` for catalogue tools
"""

import json
import os
import sys
import time
from unittest.mock import MagicMock, patch

import pytest

# Shorthand patch-target prefixes for each submodule.
_HELPERS = "geostars.gee.mcp.server.helpers"
_ANALYSIS = "geostars.gee.mcp.server.tools_analysis"
_CATALOGUE = "geostars.gee.mcp.server.tools_catalogue"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def server():
    """Import the server module with GEE mocked out."""
    mods_to_remove = [k for k in sys.modules if k.startswith("geostars.gee.mcp.server")]
    for k in mods_to_remove:
        del sys.modules[k]

    with patch("geostars.gee.mcp.server.auth.setup_gee"):
        import geostars.gee.mcp.server as srv

        yield srv

    mods_to_remove = [k for k in sys.modules if k.startswith("geostars.gee.mcp.server")]
    for k in mods_to_remove:
        del sys.modules[k]


# ---------------------------------------------------------------------------
# DownloadParams validation
# ---------------------------------------------------------------------------


class TestDownloadParams:
    """Pydantic model validation for DownloadParams."""

    def test_valid_bounding_box(self, server):
        params = server.DownloadParams(
            bounding_box=[52.0, 24.0, 53.0, 25.0],
            start_date="2020-01-01",
            end_date="2020-12-31",
        )
        assert params.bounding_box == [52.0, 24.0, 53.0, 25.0]
        assert params.scale == 10
        assert params.bands == "B4,B3,B2"

    def test_valid_lat_lon(self, server):
        params = server.DownloadParams(
            latitude=24.0,
            longitude=52.0,
            start_date="2020-01-01",
            end_date="2020-12-31",
        )
        assert params.latitude == 24.0
        assert params.longitude == 52.0

    def test_valid_geojson(self, server):
        geojson = json.dumps(
            {
                "type": "Polygon",
                "coordinates": [[[52, 24], [53, 24], [53, 25], [52, 25], [52, 24]]],
            }
        )
        params = server.DownloadParams(
            region_geojson=geojson,
            start_date="2020-01-01",
            end_date="2020-12-31",
        )
        assert params.region_geojson == geojson

    def test_no_location_raises(self, server):
        with pytest.raises(ValueError, match="Either latitude/longitude"):
            server.DownloadParams(
                start_date="2020-01-01",
                end_date="2020-12-31",
            )

    def test_multiple_locations_raises(self, server):
        with pytest.raises(ValueError, match="Provide only one"):
            server.DownloadParams(
                latitude=24.0,
                longitude=52.0,
                bounding_box=[52, 24, 53, 25],
                start_date="2020-01-01",
                end_date="2020-12-31",
            )

    def test_bad_bbox_length_raises(self, server):
        with pytest.raises(ValueError, match="exactly four coordinates"):
            server.DownloadParams(
                bounding_box=[52, 24, 53],
                start_date="2020-01-01",
                end_date="2020-12-31",
            )

    def test_defaults(self, server):
        params = server.DownloadParams(
            latitude=10.0,
            longitude=20.0,
            start_date="2023-01-01",
            end_date="2023-06-01",
        )
        assert params.dataset == "COPERNICUS/S2_SR_HARMONIZED"
        assert params.max_cloud_cover == 20.0
        assert params.image_count == 1
        assert params.buffer_m == 1000

    def test_custom_values(self, server):
        params = server.DownloadParams(
            bounding_box=[1.0, 2.0, 3.0, 4.0],
            start_date="2022-01-01",
            end_date="2022-12-31",
            scale=30,
            bands="B5,B6",
            dataset="LANDSAT/LC08/C02/T1_L2",
            max_cloud_cover=50.0,
            image_count=5,
        )
        assert params.scale == 30
        assert params.bands == "B5,B6"
        assert params.dataset == "LANDSAT/LC08/C02/T1_L2"
        assert params.max_cloud_cover == 50.0
        assert params.image_count == 5


# ---------------------------------------------------------------------------
# list_datasets
# ---------------------------------------------------------------------------


class TestListDatasets:
    """Tests for the list_datasets tool."""

    def _call(self, server):
        """Call the underlying list_datasets function."""
        return server.list_datasets()

    def test_returns_json_array(self, server):
        html = """
        <html><body>
        <a href="/earth-engine/datasets/catalog/COPERNICUS_S2">Sentinel-2</a>
        <a href="/earth-engine/datasets/catalog/LANDSAT_LC08">Landsat 8</a>
        <a href="/other/link">Not a dataset</a>
        </body></html>
        """
        mock_response = MagicMock()
        mock_response.text = html
        mock_response.raise_for_status = MagicMock()

        server._datasets_cache = None
        server._datasets_last_update = 0

        with (
            patch(f"{_CATALOGUE}.requests.get", return_value=mock_response),
            patch(f"{_CATALOGUE}._fetch_stac_json", return_value=None),
        ):
            result = self._call(server)

        datasets = json.loads(result)
        assert isinstance(datasets, list)
        assert len(datasets) == 2

        ids = {d["catalog_id"] for d in datasets}
        assert "COPERNICUS_S2" in ids
        assert "LANDSAT_LC08" in ids

    def test_caching(self, server):
        server._datasets_cache = '[{"id": "cached"}]'
        server._datasets_last_update = time.time()

        result = self._call(server)
        assert result == '[{"id": "cached"}]'

    def test_deduplication(self, server):
        html = """
        <html><body>
        <a href="/earth-engine/datasets/catalog/COPERNICUS_S2">Sentinel-2</a>
        <a href="/earth-engine/datasets/catalog/COPERNICUS_S2">Sentinel-2 again</a>
        </body></html>
        """
        mock_response = MagicMock()
        mock_response.text = html
        mock_response.raise_for_status = MagicMock()

        server._datasets_cache = None
        server._datasets_last_update = 0

        with (
            patch(f"{_CATALOGUE}.requests.get", return_value=mock_response),
            patch(f"{_CATALOGUE}._fetch_stac_json", return_value=None),
            patch(f"{_CATALOGUE}.os.path.exists", return_value=False),
        ):
            result = self._call(server)

        datasets = json.loads(result)
        assert len(datasets) == 1

    def test_timeout_returns_error_string(self, server):
        import requests as req

        server._datasets_cache = None
        server._datasets_last_update = 0

        with (
            patch(
                f"{_CATALOGUE}.requests.get",
                side_effect=req.exceptions.Timeout("timed out"),
            ),
            patch(f"{_CATALOGUE}.os.path.exists", return_value=False),
        ):
            result = self._call(server)

        assert "timed out" in result.lower()

    def test_empty_catalog(self, server):
        html = "<html><body><p>No datasets here</p></body></html>"
        mock_response = MagicMock()
        mock_response.text = html
        mock_response.raise_for_status = MagicMock()

        server._datasets_cache = None
        server._datasets_last_update = 0

        with (
            patch(f"{_CATALOGUE}.requests.get", return_value=mock_response),
            patch(f"{_CATALOGUE}._fetch_stac_json", return_value=None),
            patch(f"{_CATALOGUE}.os.path.exists", return_value=False),
        ):
            result = self._call(server)

        datasets = json.loads(result)
        assert datasets == []


# ---------------------------------------------------------------------------
# get_dataset_info
# ---------------------------------------------------------------------------


class TestGetDatasetInfo:
    """Tests for the get_dataset_info tool."""

    def _call(self, server, dataset_id):
        return server.get_dataset_info(dataset_id)

    def test_404_returns_error_json(self, server):
        mock_response = MagicMock()
        mock_response.status_code = 404

        with patch(f"{_CATALOGUE}.requests.get", return_value=mock_response):
            result = self._call(server, "NONEXISTENT/DATASET")

        parsed = json.loads(result)
        assert parsed["error"] == "Dataset not found"
        assert parsed["id"] == "NONEXISTENT/DATASET"

    def test_slash_to_underscore_in_url(self, server):
        mock_response = MagicMock()
        mock_response.status_code = 404

        with patch(
            f"{_CATALOGUE}.requests.get", return_value=mock_response
        ) as mock_get:
            self._call(server, "COPERNICUS/S2_SR")

        called_url = mock_get.call_args[0][0]
        assert "COPERNICUS_S2_SR" in called_url
        assert "COPERNICUS/S2_SR" not in called_url

    def test_timeout_returns_error_json(self, server):
        import requests as req

        with patch(
            f"{_CATALOGUE}.requests.get",
            side_effect=req.exceptions.Timeout("timed out"),
        ):
            result = self._call(server, "SOME/DATASET")

        parsed = json.loads(result)
        assert parsed["error"] == "Request timed out"

    def test_successful_fetch_strips_header(self, server):
        md_content = "navigation stuff\n# Dataset Title\nSome content here"
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.raise_for_status = MagicMock()

        mock_result = MagicMock()
        mock_result.text_content = md_content

        with (
            patch(f"{_CATALOGUE}.requests.get", return_value=mock_response),
            patch(f"{_CATALOGUE}.MarkItDown") as mock_md_cls,
        ):
            mock_md_cls.return_value.convert_response.return_value = mock_result
            result = self._call(server, "TEST/DATASET")

        assert result.startswith("\n# Dataset Title")
        assert "navigation stuff" not in result


# ---------------------------------------------------------------------------
# extract_metadata
# ---------------------------------------------------------------------------


class TestExtractMetadata:
    """Tests for the extract_metadata tool."""

    def _call(self, server, dataset_id):
        return server.extract_metadata(dataset_id)

    def test_propagates_error_from_get_dataset_info(self, server):
        error_json = json.dumps({"error": "Dataset not found", "id": "BAD"})

        with patch(
            f"{_CATALOGUE}._get_dataset_info",
            return_value=error_json,
        ):
            result = self._call(server, "BAD")

        assert result == error_json

    def test_returns_structured_json(self, server):
        import pandas as pd

        fake_page = "\n# Test\nSome content"
        fake_metadata = {
            "data": pd.DataFrame(
                [
                    {
                        "section": "Test",
                        "header_level": 1,
                        "position": 0,
                        "content": "x",
                    }
                ]
            ),
            "pixel_size": "10 meters",
            "availability_start_date": "2020-01-01",
            "availability_end_date": "2023-12-31",
            "cadence": "5 days",
        }

        with (
            patch(
                f"{_CATALOGUE}._get_dataset_info",
                return_value=fake_page,
            ),
            patch(
                "geostars.gee.utils.extract_dataset_metadata",
                return_value=fake_metadata,
            ),
        ):
            result = self._call(server, "TEST/DATASET")

        parsed = json.loads(result)
        assert parsed["pixel_size"] == "10 meters"
        assert parsed["cadence"] == "5 days"
        assert isinstance(parsed["data"], list)


# ---------------------------------------------------------------------------
# analyze_metadata
# ---------------------------------------------------------------------------


class TestAnalyzeMetadata:
    """Tests for the analyze_metadata tool."""

    def _call(self, server, dataset_id):
        return server.analyze_metadata(dataset_id)

    def test_missing_api_key_returns_error(self, server):
        fake_page = "\n# Test\nContent"

        env = {k: v for k, v in os.environ.items()}
        env.pop("GEMINI_API_KEY", None)
        env.pop("GOOGLE_API_KEY", None)

        with (
            patch(
                f"{_CATALOGUE}._get_dataset_info",
                return_value=fake_page,
            ),
            patch.dict("os.environ", env, clear=True),
        ):
            result = self._call(server, "TEST/DATASET")

        parsed = json.loads(result)
        assert "error" in parsed
        assert "GEMINI_API_KEY" in parsed["error"]

    def test_propagates_error_from_get_dataset_info(self, server):
        error_json = json.dumps({"error": "Dataset not found"})

        with patch(
            f"{_CATALOGUE}._get_dataset_info",
            return_value=error_json,
        ):
            result = self._call(server, "BAD/ID")

        assert result == error_json


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------


class TestPrompts:
    """Tests for MCP prompt functions."""

    def test_get_llm_prompt_contains_query(self, server):
        result = server.get_llm_prompt("NDVI for California")
        assert "NDVI for California" in result
        assert "download_satellite_image" in result

    def test_get_metadata_prompt_contains_query(self, server):
        result = server.get_metadata_prompt("Sentinel-2 bands")
        assert "Sentinel-2 bands" in result
        assert "list_datasets" in result
        assert "extract_metadata" in result

    def test_get_llm_prompt_coordinate_guidance(self, server):
        result = server.get_llm_prompt("test query")
        assert "longitude, latitude" in result
        assert "bounding_box" in result
        assert "region_geojson" in result


# ---------------------------------------------------------------------------
# MCP instance
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# RegionParams validation
# ---------------------------------------------------------------------------


class TestRegionParams:
    """Pydantic model validation for RegionParams."""

    def test_valid_bounding_box(self, server):
        params = server.RegionParams(
            bounding_box=[52.0, 24.0, 53.0, 25.0],
        )
        assert params.bounding_box == [52.0, 24.0, 53.0, 25.0]
        assert params.buffer_m == 1000

    def test_valid_lat_lon(self, server):
        params = server.RegionParams(
            latitude=24.0,
            longitude=52.0,
        )
        assert params.latitude == 24.0

    def test_no_location_raises(self, server):
        with pytest.raises(ValueError, match="Either latitude/longitude"):
            server.RegionParams()

    def test_multiple_locations_raises(self, server):
        with pytest.raises(ValueError, match="Provide only one"):
            server.RegionParams(
                latitude=24.0,
                longitude=52.0,
                bounding_box=[52, 24, 53, 25],
            )


# ---------------------------------------------------------------------------
# _build_region
# ---------------------------------------------------------------------------


class TestBuildRegion:
    """Tests for the _build_region helper."""

    def test_from_bounding_box(self, server):
        params = server.RegionParams(bounding_box=[52.0, 24.0, 53.0, 25.0])
        mock_polygon = MagicMock()
        with patch(f"{_HELPERS}.ee") as mock_ee:
            mock_ee.Geometry.Polygon.return_value = mock_polygon
            result = server._build_region(params)
        assert result == mock_polygon
        mock_ee.Geometry.Polygon.assert_called_once()

    def test_from_lat_lon(self, server):
        params = server.RegionParams(latitude=24.0, longitude=52.0, buffer_m=500)
        mock_point = MagicMock()
        mock_buffered = MagicMock()
        mock_point.buffer.return_value = mock_buffered
        with patch(f"{_HELPERS}.ee") as mock_ee:
            mock_ee.Geometry.Point.return_value = mock_point
            result = server._build_region(params)
        assert result == mock_buffered
        mock_point.buffer.assert_called_once_with(500)

    def test_from_geojson(self, server):
        geojson = json.dumps(
            {
                "type": "Polygon",
                "coordinates": [[[52, 24], [53, 24], [53, 25], [52, 25], [52, 24]]],
            }
        )
        params = server.RegionParams(region_geojson=geojson)
        mock_geom = MagicMock()
        with patch(f"{_HELPERS}.ee") as mock_ee:
            mock_ee.Geometry.return_value = mock_geom
            result = server._build_region(params)
        assert result == mock_geom

    def test_invalid_geojson_raises(self, server):
        params = server.RegionParams(region_geojson="not valid json")
        with patch(f"{_HELPERS}.ee") as mock_ee:
            mock_ee.Geometry.side_effect = Exception("bad geojson")
            with pytest.raises(ValueError, match="Invalid GeoJSON"):
                server._build_region(params)


# ---------------------------------------------------------------------------
# ComputeIndexParams validation
# ---------------------------------------------------------------------------


class TestComputeIndexParams:
    """Pydantic validation for ComputeIndexParams."""

    def test_valid_with_index_name(self, server):
        params = server.ComputeIndexParams(
            bounding_box=[52.0, 24.0, 53.0, 25.0],
            start_date="2023-01-01",
            end_date="2023-12-31",
            index_name="NDVI",
        )
        assert params.index_name == "NDVI"

    def test_valid_with_expression(self, server):
        params = server.ComputeIndexParams(
            bounding_box=[52.0, 24.0, 53.0, 25.0],
            start_date="2023-01-01",
            end_date="2023-12-31",
            expression="(B8 - B4) / (B8 + B4)",
        )
        assert params.expression == "(B8 - B4) / (B8 + B4)"

    def test_neither_index_nor_expression_raises(self, server):
        with pytest.raises(ValueError, match="Exactly one of"):
            server.ComputeIndexParams(
                bounding_box=[52.0, 24.0, 53.0, 25.0],
                start_date="2023-01-01",
                end_date="2023-12-31",
            )

    def test_both_index_and_expression_raises(self, server):
        with pytest.raises(ValueError, match="Provide only one of"):
            server.ComputeIndexParams(
                bounding_box=[52.0, 24.0, 53.0, 25.0],
                start_date="2023-01-01",
                end_date="2023-12-31",
                index_name="NDVI",
                expression="(B8 - B4) / (B8 + B4)",
            )

    def test_unknown_index_raises(self, server):
        with pytest.raises(ValueError, match="Unknown index_name"):
            server.ComputeIndexParams(
                bounding_box=[52.0, 24.0, 53.0, 25.0],
                start_date="2023-01-01",
                end_date="2023-12-31",
                index_name="FAKE_INDEX",
            )

    def test_defaults(self, server):
        params = server.ComputeIndexParams(
            latitude=24.0,
            longitude=52.0,
            start_date="2023-01-01",
            end_date="2023-12-31",
            index_name="NDVI",
        )
        assert params.scale == 10
        assert params.max_cloud_cover == 20.0
        assert params.download is False
        assert params.dataset == "COPERNICUS/S2_SR_HARMONIZED"


# ---------------------------------------------------------------------------
# compute_index tool
# ---------------------------------------------------------------------------


class TestComputeIndex:
    """Tests for the compute_index tool with mocked GEE."""

    def _call(self, server, **kwargs):
        args = server.ComputeIndexParams(**kwargs)
        return server._compute_index(args)

    def test_returns_stats(self, server):
        mock_region = MagicMock()
        mock_collection = MagicMock()
        mock_composite = MagicMock()
        mock_index_image = MagicMock()

        mock_collection.size.return_value.getInfo.return_value = 5
        mock_collection.median.return_value = mock_composite
        mock_composite.normalizedDifference.return_value.rename.return_value = (
            mock_index_image
        )
        mock_index_image.reduceRegion.return_value.getInfo.return_value = {
            "NDVI_mean": 0.4,
            "NDVI_min": 0.1,
            "NDVI_max": 0.8,
            "NDVI_stdDev": 0.1,
            "NDVI_median": 0.4,
        }

        with (
            patch(f"{_ANALYSIS}._build_region", return_value=mock_region),
            patch(
                f"{_ANALYSIS}._build_collection",
                return_value=mock_collection,
            ),
            patch(f"{_ANALYSIS}.ee") as mock_ee,
        ):
            mock_ee.Reducer.mean.return_value = MagicMock()
            mock_ee.Reducer.min.return_value = MagicMock()
            mock_ee.Reducer.max.return_value = MagicMock()
            mock_ee.Reducer.stdDev.return_value = MagicMock()
            mock_ee.Reducer.median.return_value = MagicMock()

            result = self._call(
                server,
                bounding_box=[52.0, 24.0, 53.0, 25.0],
                start_date="2023-01-01",
                end_date="2023-12-31",
                index_name="NDVI",
            )

        assert result["index"] == "NDVI"
        assert "stats" in result
        assert result["image_count_in_collection"] == 5

    def test_no_images_returns_error(self, server):
        mock_region = MagicMock()
        mock_collection = MagicMock()
        mock_collection.size.return_value.getInfo.return_value = 0

        with (
            patch(f"{_ANALYSIS}._build_region", return_value=mock_region),
            patch(
                f"{_ANALYSIS}._build_collection",
                return_value=mock_collection,
            ),
        ):
            result = self._call(
                server,
                bounding_box=[52.0, 24.0, 53.0, 25.0],
                start_date="2023-01-01",
                end_date="2023-12-31",
                index_name="NDVI",
            )

        assert "error" in result

    def test_download_flag_includes_url(self, server):
        mock_region = MagicMock()
        mock_region.bounds.return_value.getInfo.return_value = {
            "coordinates": [[[52, 24], [53, 24], [53, 25], [52, 25], [52, 24]]]
        }
        mock_collection = MagicMock()
        mock_composite = MagicMock()
        mock_index_image = MagicMock()

        mock_collection.size.return_value.getInfo.return_value = 3
        mock_collection.median.return_value = mock_composite
        mock_composite.normalizedDifference.return_value.rename.return_value = (
            mock_index_image
        )
        mock_index_image.reduceRegion.return_value.getInfo.return_value = {}
        mock_index_image.getDownloadURL.return_value = (
            "https://example.com/download.tif"
        )

        with (
            patch(f"{_ANALYSIS}._build_region", return_value=mock_region),
            patch(
                f"{_ANALYSIS}._build_collection",
                return_value=mock_collection,
            ),
            patch(f"{_ANALYSIS}.ee") as mock_ee,
        ):
            mock_ee.Reducer.mean.return_value = MagicMock()
            mock_ee.Reducer.min.return_value = MagicMock()
            mock_ee.Reducer.max.return_value = MagicMock()
            mock_ee.Reducer.stdDev.return_value = MagicMock()
            mock_ee.Reducer.median.return_value = MagicMock()

            result = self._call(
                server,
                bounding_box=[52.0, 24.0, 53.0, 25.0],
                start_date="2023-01-01",
                end_date="2023-12-31",
                index_name="NDWI",
                download=True,
            )

        assert result["download_url"] == "https://example.com/download.tif"

    def test_mcp_tool_wrapper(self, server):
        """The @mcp.tool wrapper calls _compute_index."""
        with patch(f"{_ANALYSIS}._compute_index", return_value={"ok": True}) as mock_fn:
            result = server.compute_index(
                server.ComputeIndexParams(
                    bounding_box=[52.0, 24.0, 53.0, 25.0],
                    start_date="2023-01-01",
                    end_date="2023-12-31",
                    index_name="NDVI",
                )
            )
        mock_fn.assert_called_once()
        assert result == {"ok": True}


# ---------------------------------------------------------------------------
# ZonalStatsParams validation
# ---------------------------------------------------------------------------


class TestZonalStatsParams:
    """Pydantic validation for ZonalStatsParams."""

    def test_defaults(self, server):
        params = server.ZonalStatsParams(
            bounding_box=[52.0, 24.0, 53.0, 25.0],
            start_date="2023-01-01",
            end_date="2023-12-31",
        )
        assert params.reducers == "mean,median,min,max,stdDev"
        assert params.bands is None
        assert params.index_name is None
        assert params.download is False
        assert params.scale == 10

    def test_custom_reducers(self, server):
        params = server.ZonalStatsParams(
            bounding_box=[52.0, 24.0, 53.0, 25.0],
            start_date="2023-01-01",
            end_date="2023-12-31",
            reducers="mean,sum",
        )
        assert params.reducers == "mean,sum"


# ---------------------------------------------------------------------------
# zonal_statistics tool
# ---------------------------------------------------------------------------


class TestZonalStatistics:
    """Tests for the zonal_statistics tool with mocked GEE."""

    def _call(self, server, **kwargs):
        args = server.ZonalStatsParams(**kwargs)
        return server._zonal_statistics(args)

    def test_returns_stats_for_bands(self, server):
        mock_region = MagicMock()
        mock_region.area.return_value.getInfo.return_value = 1000000.0
        mock_collection = MagicMock()
        mock_composite = MagicMock()
        mock_selected = MagicMock()

        mock_collection.size.return_value.getInfo.return_value = 10
        mock_collection.median.return_value = mock_composite
        mock_composite.select.return_value = mock_selected
        mock_selected.reduceRegion.return_value.getInfo.return_value = {
            "B4_mean": 1200,
            "B4_median": 1150,
        }

        with (
            patch(f"{_ANALYSIS}._build_region", return_value=mock_region),
            patch(
                f"{_ANALYSIS}._build_collection",
                return_value=mock_collection,
            ),
            patch(f"{_ANALYSIS}.ee") as mock_ee,
        ):
            mock_ee.Reducer.mean.return_value = MagicMock()
            mock_ee.Reducer.median.return_value = MagicMock()
            mock_ee.Reducer.min.return_value = MagicMock()
            mock_ee.Reducer.max.return_value = MagicMock()
            mock_ee.Reducer.stdDev.return_value = MagicMock()

            result = self._call(
                server,
                bounding_box=[52.0, 24.0, 53.0, 25.0],
                start_date="2023-01-01",
                end_date="2023-12-31",
                bands="B4",
            )

        assert result["dataset"] == "COPERNICUS/S2_SR_HARMONIZED"
        assert result["region_area_m2"] == 1000000.0
        assert "statistics" in result

    def test_no_images_returns_error(self, server):
        mock_region = MagicMock()
        mock_collection = MagicMock()
        mock_collection.size.return_value.getInfo.return_value = 0

        with (
            patch(f"{_ANALYSIS}._build_region", return_value=mock_region),
            patch(
                f"{_ANALYSIS}._build_collection",
                return_value=mock_collection,
            ),
        ):
            result = self._call(
                server,
                bounding_box=[52.0, 24.0, 53.0, 25.0],
                start_date="2023-01-01",
                end_date="2023-12-31",
            )

        assert "error" in result

    def test_mcp_tool_wrapper(self, server):
        with patch(
            f"{_ANALYSIS}._zonal_statistics", return_value={"ok": True}
        ) as mock_fn:
            result = server.zonal_statistics(
                server.ZonalStatsParams(
                    bounding_box=[52.0, 24.0, 53.0, 25.0],
                    start_date="2023-01-01",
                    end_date="2023-12-31",
                )
            )
        mock_fn.assert_called_once()
        assert result == {"ok": True}


# ---------------------------------------------------------------------------
# TemporalCompositeParams validation
# ---------------------------------------------------------------------------


class TestTemporalCompositeParams:
    """Pydantic validation for TemporalCompositeParams."""

    def test_defaults(self, server):
        params = server.TemporalCompositeParams(
            bounding_box=[52.0, 24.0, 53.0, 25.0],
            start_date="2023-01-01",
            end_date="2023-12-31",
        )
        assert params.method == "median"
        assert params.bands == "B4,B3,B2"
        assert params.scale == 10

    def test_invalid_method_raises(self, server):
        with pytest.raises(ValueError, match="Invalid method"):
            server.TemporalCompositeParams(
                bounding_box=[52.0, 24.0, 53.0, 25.0],
                start_date="2023-01-01",
                end_date="2023-12-31",
                method="invalid_method",
            )

    def test_valid_methods(self, server):
        for method in ("median", "mosaic", "greenest", "most_recent"):
            params = server.TemporalCompositeParams(
                bounding_box=[52.0, 24.0, 53.0, 25.0],
                start_date="2023-01-01",
                end_date="2023-12-31",
                method=method,
            )
            assert params.method == method


# ---------------------------------------------------------------------------
# temporal_composite tool
# ---------------------------------------------------------------------------


class TestTemporalComposite:
    """Tests for the temporal_composite tool with mocked GEE."""

    def _call(self, server, **kwargs):
        args = server.TemporalCompositeParams(**kwargs)
        return server._temporal_composite(args)

    def _setup_mocks(self, server, count=5):
        mock_region = MagicMock()
        mock_collection = MagicMock()
        mock_collection.size.return_value.getInfo.return_value = count
        mock_composite = MagicMock()
        mock_selected = MagicMock()
        mock_clipped = MagicMock()

        mock_collection.median.return_value = mock_composite
        mock_collection.sort.return_value.mosaic.return_value = mock_composite
        mock_collection.sort.return_value.first.return_value = mock_composite
        mock_collection.map.return_value.qualityMosaic.return_value = mock_composite
        mock_composite.select.return_value = mock_selected
        mock_selected.clip.return_value = mock_clipped

        return mock_region, mock_collection, mock_clipped

    def test_median_method(self, server):
        mock_region, mock_collection, mock_clipped = self._setup_mocks(server)

        with (
            patch(f"{_ANALYSIS}._build_region", return_value=mock_region),
            patch(
                f"{_ANALYSIS}._build_collection",
                return_value=mock_collection,
            ),
            patch(
                f"{_ANALYSIS}._download_with_fallback",
                return_value=["/tmp/test.tif"],
            ),
        ):
            result = self._call(
                server,
                bounding_box=[52.0, 24.0, 53.0, 25.0],
                start_date="2023-01-01",
                end_date="2023-12-31",
                method="median",
            )

        assert result["method"] == "median"
        assert result["files"] == ["/tmp/test.tif"]
        assert result["image_count_in_collection"] == 5

    def test_mosaic_method(self, server):
        mock_region, mock_collection, mock_clipped = self._setup_mocks(server)

        with (
            patch(f"{_ANALYSIS}._build_region", return_value=mock_region),
            patch(
                f"{_ANALYSIS}._build_collection",
                return_value=mock_collection,
            ),
            patch(
                f"{_ANALYSIS}._download_with_fallback",
                return_value=["/tmp/test.tif"],
            ),
        ):
            result = self._call(
                server,
                bounding_box=[52.0, 24.0, 53.0, 25.0],
                start_date="2023-01-01",
                end_date="2023-12-31",
                method="mosaic",
            )

        assert result["method"] == "mosaic"

    def test_greenest_method(self, server):
        mock_region, mock_collection, mock_clipped = self._setup_mocks(server)

        with (
            patch(f"{_ANALYSIS}._build_region", return_value=mock_region),
            patch(
                f"{_ANALYSIS}._build_collection",
                return_value=mock_collection,
            ),
            patch(
                f"{_ANALYSIS}._download_with_fallback",
                return_value=["/tmp/test.tif"],
            ),
        ):
            result = self._call(
                server,
                bounding_box=[52.0, 24.0, 53.0, 25.0],
                start_date="2023-01-01",
                end_date="2023-12-31",
                method="greenest",
            )

        assert result["method"] == "greenest"

    def test_most_recent_method(self, server):
        mock_region, mock_collection, mock_clipped = self._setup_mocks(server)

        with (
            patch(f"{_ANALYSIS}._build_region", return_value=mock_region),
            patch(
                f"{_ANALYSIS}._build_collection",
                return_value=mock_collection,
            ),
            patch(
                f"{_ANALYSIS}._download_with_fallback",
                return_value=["/tmp/test.tif"],
            ),
        ):
            result = self._call(
                server,
                bounding_box=[52.0, 24.0, 53.0, 25.0],
                start_date="2023-01-01",
                end_date="2023-12-31",
                method="most_recent",
            )

        assert result["method"] == "most_recent"

    def test_no_images_returns_error(self, server):
        mock_region, mock_collection, _ = self._setup_mocks(server, count=0)

        with (
            patch(f"{_ANALYSIS}._build_region", return_value=mock_region),
            patch(
                f"{_ANALYSIS}._build_collection",
                return_value=mock_collection,
            ),
        ):
            result = self._call(
                server,
                bounding_box=[52.0, 24.0, 53.0, 25.0],
                start_date="2023-01-01",
                end_date="2023-12-31",
            )

        assert "error" in result

    def test_mcp_tool_wrapper(self, server):
        with patch(
            f"{_ANALYSIS}._temporal_composite", return_value={"ok": True}
        ) as mock_fn:
            result = server.temporal_composite(
                server.TemporalCompositeParams(
                    bounding_box=[52.0, 24.0, 53.0, 25.0],
                    start_date="2023-01-01",
                    end_date="2023-12-31",
                )
            )
        mock_fn.assert_called_once()
        assert result == {"ok": True}


# ---------------------------------------------------------------------------
# MCP instance
# ---------------------------------------------------------------------------


class TestMCPInstance:
    """Verify the FastMCP instance is configured correctly."""

    def test_mcp_server_name(self, server):
        assert server.mcp.name == "geostars-gee"


# ---------------------------------------------------------------------------
# _build_collection — cloud filter enhancements
# ---------------------------------------------------------------------------


class TestBuildCollectionCloudFilter:
    """Tests for the updated _build_collection cloud filtering."""

    def test_landsat_auto_detects_cloud_cover(self, server):
        with patch(f"{_HELPERS}.ee") as mock_ee:
            mock_coll = MagicMock()
            mock_ee.ImageCollection.return_value = mock_coll
            mock_coll.filterDate.return_value = mock_coll
            mock_coll.filterBounds.return_value = mock_coll
            mock_coll.filter.return_value = mock_coll

            server._build_collection(
                "LANDSAT/LC08/C02/T1_L2",
                "2023-01-01",
                "2023-12-31",
                MagicMock(),
                max_cloud_cover=30.0,
            )

            mock_ee.Filter.lt.assert_called_once_with("CLOUD_COVER", 30.0)

    def test_custom_cloud_property_takes_precedence(self, server):
        with patch(f"{_HELPERS}.ee") as mock_ee:
            mock_coll = MagicMock()
            mock_ee.ImageCollection.return_value = mock_coll
            mock_coll.filterDate.return_value = mock_coll
            mock_coll.filterBounds.return_value = mock_coll
            mock_coll.filter.return_value = mock_coll

            server._build_collection(
                "COPERNICUS/S2_SR_HARMONIZED",
                "2023-01-01",
                "2023-12-31",
                MagicMock(),
                max_cloud_cover=25.0,
                cloud_filter_property="MY_CUSTOM_PROP",
            )

            mock_ee.Filter.lt.assert_called_once_with("MY_CUSTOM_PROP", 25.0)

    def test_no_cloud_filter_when_none(self, server):
        with patch(f"{_HELPERS}.ee") as mock_ee:
            mock_coll = MagicMock()
            mock_ee.ImageCollection.return_value = mock_coll
            mock_coll.filterDate.return_value = mock_coll
            mock_coll.filterBounds.return_value = mock_coll

            server._build_collection(
                "MODIS/006/MOD10A1",
                "2023-01-01",
                "2023-12-31",
                MagicMock(),
                max_cloud_cover=None,
            )

            mock_coll.filter.assert_not_called()


# ---------------------------------------------------------------------------
# _resolve_target_image
# ---------------------------------------------------------------------------


class TestResolveTargetImage:
    """Tests for the _resolve_target_image helper."""

    def test_index_name(self, server):
        composite = MagicMock()
        mock_result = MagicMock()
        composite.normalizedDifference.return_value.rename.return_value = mock_result
        result = server._resolve_target_image(composite, index_name="NDVI")
        composite.normalizedDifference.assert_called_once()
        assert result == mock_result

    def test_expression(self, server):
        composite = MagicMock()
        composite.bandNames.return_value.getInfo.return_value = ["B4", "B8"]
        mock_result = MagicMock()
        composite.expression.return_value.rename.return_value = mock_result
        result = server._resolve_target_image(
            composite, expression="(B8 - B4) / (B8 + B4)"
        )
        assert result == mock_result

    def test_bands(self, server):
        composite = MagicMock()
        mock_result = MagicMock()
        composite.select.return_value = mock_result
        result = server._resolve_target_image(composite, bands="B4,B3,B2")
        composite.select.assert_called_once_with(["B4", "B3", "B2"])
        assert result == mock_result

    def test_returns_composite_when_no_args(self, server):
        composite = MagicMock()
        result = server._resolve_target_image(composite)
        assert result == composite

    def test_unknown_index_raises(self, server):
        with pytest.raises(ValueError, match="Unknown index_name"):
            server._resolve_target_image(MagicMock(), index_name="FAKE")


# ---------------------------------------------------------------------------
# _apply_ancillary_mask
# ---------------------------------------------------------------------------


class TestApplyAncillaryMask:
    """Tests for the _apply_ancillary_mask helper."""

    def test_min_and_max(self, server):
        image = MagicMock()
        with patch(f"{_HELPERS}.ee") as mock_ee:
            mock_ancillary = MagicMock()
            mock_ee.Image.return_value.select.return_value = mock_ancillary
            mock_const = MagicMock()
            mock_ee.Image.constant.return_value = mock_const
            mock_const.And.return_value = mock_const

            server._apply_ancillary_mask(
                image,
                "USGS/SRTMGL1_003",
                "elevation",
                mask_min=1500.0,
                mask_max=3000.0,
            )

        image.updateMask.assert_called_once()

    def test_min_only(self, server):
        image = MagicMock()
        with patch(f"{_HELPERS}.ee") as mock_ee:
            mock_ancillary = MagicMock()
            mock_ee.Image.return_value.select.return_value = mock_ancillary
            mock_const = MagicMock()
            mock_ee.Image.constant.return_value = mock_const
            mock_const.And.return_value = mock_const

            server._apply_ancillary_mask(
                image,
                "USGS/SRTMGL1_003",
                "elevation",
                mask_min=1500.0,
            )

        image.updateMask.assert_called_once()


# ---------------------------------------------------------------------------
# _apply_pixel_mask
# ---------------------------------------------------------------------------


class TestApplyPixelMask:
    """Tests for the _apply_pixel_mask helper."""

    def test_masks_with_min_and_max(self, server):
        image = MagicMock()
        with patch(f"{_HELPERS}.ee") as mock_ee:
            mock_qa = MagicMock()
            image.select.return_value = mock_qa
            mock_const = MagicMock()
            mock_ee.Image.constant.return_value = mock_const
            mock_const.And.return_value = mock_const

            server._apply_pixel_mask(
                image,
                "NDSI_Snow_Cover",
                pixel_mask_min=0.0,
                pixel_mask_max=100.0,
            )

        image.select.assert_called_once_with("NDSI_Snow_Cover")
        assert mock_const.And.call_count == 2
        image.updateMask.assert_called_once()

    def test_masks_with_min_only(self, server):
        image = MagicMock()
        with patch(f"{_HELPERS}.ee") as mock_ee:
            mock_qa = MagicMock()
            image.select.return_value = mock_qa
            mock_const = MagicMock()
            mock_ee.Image.constant.return_value = mock_const
            mock_const.And.return_value = mock_const

            server._apply_pixel_mask(
                image,
                "NDSI_Snow_Cover",
                pixel_mask_min=0.0,
            )

        mock_const.And.assert_called_once()
        image.updateMask.assert_called_once()

    def test_masks_with_max_only(self, server):
        image = MagicMock()
        with patch(f"{_HELPERS}.ee") as mock_ee:
            mock_qa = MagicMock()
            image.select.return_value = mock_qa
            mock_const = MagicMock()
            mock_ee.Image.constant.return_value = mock_const
            mock_const.And.return_value = mock_const

            server._apply_pixel_mask(
                image,
                "NDSI_Snow_Cover",
                pixel_mask_max=100.0,
            )

        mock_const.And.assert_called_once()
        image.updateMask.assert_called_once()


# ---------------------------------------------------------------------------
# MaskByRasterParams validation
# ---------------------------------------------------------------------------


class TestMaskByRasterParams:
    """Pydantic validation for MaskByRasterParams."""

    def test_valid_params(self, server):
        params = server.MaskByRasterParams(
            bounding_box=[7.0, 45.5, 8.0, 46.0],
            start_date="2023-01-01",
            end_date="2023-03-31",
            mask_dataset="USGS/SRTMGL1_003",
            mask_band="elevation",
            mask_min=1500.0,
            mask_max=3000.0,
        )
        assert params.mask_dataset == "USGS/SRTMGL1_003"
        assert params.mask_min == 1500.0

    def test_no_mask_range_raises(self, server):
        with pytest.raises(ValueError, match="At least one of mask_min or mask_max"):
            server.MaskByRasterParams(
                bounding_box=[7.0, 45.5, 8.0, 46.0],
                start_date="2023-01-01",
                end_date="2023-03-31",
                mask_dataset="USGS/SRTMGL1_003",
                mask_band="elevation",
            )

    def test_min_only_is_valid(self, server):
        params = server.MaskByRasterParams(
            bounding_box=[7.0, 45.5, 8.0, 46.0],
            start_date="2023-01-01",
            end_date="2023-03-31",
            mask_dataset="USGS/SRTMGL1_003",
            mask_band="elevation",
            mask_min=1500.0,
        )
        assert params.mask_max is None


# ---------------------------------------------------------------------------
# mask_by_raster tool
# ---------------------------------------------------------------------------


class TestMaskByRaster:
    """Tests for the mask_by_raster tool with mocked GEE."""

    def _call(self, server, **kwargs):
        args = server.MaskByRasterParams(**kwargs)
        return server._mask_by_raster(args)

    def test_returns_stats(self, server):
        mock_region = MagicMock()
        mock_collection = MagicMock()
        mock_composite = MagicMock()
        mock_target = MagicMock()
        mock_masked = MagicMock()

        mock_collection.size.return_value.getInfo.return_value = 5
        mock_collection.median.return_value = mock_composite
        mock_masked.reduceRegion.return_value.getInfo.return_value = {
            "NDVI_mean": 0.35,
        }

        with (
            patch(f"{_ANALYSIS}._build_region", return_value=mock_region),
            patch(
                f"{_ANALYSIS}._build_collection",
                return_value=mock_collection,
            ),
            patch(
                f"{_ANALYSIS}._resolve_target_image",
                return_value=mock_target,
            ),
            patch(
                f"{_ANALYSIS}._apply_ancillary_mask",
                return_value=mock_masked,
            ),
            patch(f"{_ANALYSIS}._build_reducer", return_value=MagicMock()),
        ):
            result = self._call(
                server,
                bounding_box=[7.0, 45.5, 8.0, 46.0],
                start_date="2023-01-01",
                end_date="2023-03-31",
                mask_dataset="USGS/SRTMGL1_003",
                mask_band="elevation",
                mask_min=1500.0,
                mask_max=3000.0,
                index_name="NDVI",
            )

        assert result["mask_dataset"] == "USGS/SRTMGL1_003"
        assert "stats" in result
        assert result["image_count_in_collection"] == 5

    def test_no_images_returns_error(self, server):
        mock_region = MagicMock()
        mock_collection = MagicMock()
        mock_collection.size.return_value.getInfo.return_value = 0

        with (
            patch(f"{_ANALYSIS}._build_region", return_value=mock_region),
            patch(
                f"{_ANALYSIS}._build_collection",
                return_value=mock_collection,
            ),
        ):
            result = self._call(
                server,
                bounding_box=[7.0, 45.5, 8.0, 46.0],
                start_date="2023-01-01",
                end_date="2023-03-31",
                mask_dataset="USGS/SRTMGL1_003",
                mask_band="elevation",
                mask_min=1500.0,
            )

        assert "error" in result

    def test_mcp_tool_wrapper(self, server):
        with patch(
            f"{_ANALYSIS}._mask_by_raster", return_value={"ok": True}
        ) as mock_fn:
            result = server.mask_by_raster(
                server.MaskByRasterParams(
                    bounding_box=[7.0, 45.5, 8.0, 46.0],
                    start_date="2023-01-01",
                    end_date="2023-03-31",
                    mask_dataset="USGS/SRTMGL1_003",
                    mask_band="elevation",
                    mask_min=1500.0,
                )
            )
        mock_fn.assert_called_once()
        assert result == {"ok": True}


# ---------------------------------------------------------------------------
# ThresholdAreaParams validation
# ---------------------------------------------------------------------------


class TestThresholdAreaParams:
    """Pydantic validation for ThresholdAreaParams."""

    def test_valid_with_band(self, server):
        params = server.ThresholdAreaParams(
            bounding_box=[7.0, 45.5, 8.0, 46.0],
            start_date="2023-01-01",
            end_date="2023-03-31",
            band="NDSI_Snow_Cover",
            threshold=40.0,
        )
        assert params.band == "NDSI_Snow_Cover"
        assert params.operator == "gte"

    def test_no_target_raises(self, server):
        with pytest.raises(ValueError, match="Exactly one of"):
            server.ThresholdAreaParams(
                bounding_box=[7.0, 45.5, 8.0, 46.0],
                start_date="2023-01-01",
                end_date="2023-03-31",
                threshold=40.0,
            )

    def test_multiple_targets_raises(self, server):
        with pytest.raises(ValueError, match="Exactly one of"):
            server.ThresholdAreaParams(
                bounding_box=[7.0, 45.5, 8.0, 46.0],
                start_date="2023-01-01",
                end_date="2023-03-31",
                band="B4",
                index_name="NDVI",
                threshold=0.3,
            )

    def test_invalid_operator_raises(self, server):
        with pytest.raises(ValueError, match="Invalid operator"):
            server.ThresholdAreaParams(
                bounding_box=[7.0, 45.5, 8.0, 46.0],
                start_date="2023-01-01",
                end_date="2023-03-31",
                band="B4",
                threshold=0.3,
                operator="invalid",
            )

    def test_valid_operators(self, server):
        for op in ("gte", "gt", "lte", "lt", "eq"):
            params = server.ThresholdAreaParams(
                bounding_box=[7.0, 45.5, 8.0, 46.0],
                start_date="2023-01-01",
                end_date="2023-03-31",
                band="B4",
                threshold=0.3,
                operator=op,
            )
            assert params.operator == op


# ---------------------------------------------------------------------------
# threshold_area tool
# ---------------------------------------------------------------------------


class TestThresholdArea:
    """Tests for the threshold_area tool with mocked GEE."""

    def _call(self, server, **kwargs):
        args = server.ThresholdAreaParams(**kwargs)
        return server._threshold_area(args)

    def test_returns_area(self, server):
        mock_region = MagicMock()
        mock_region.area.return_value.getInfo.return_value = 5e9
        mock_collection = MagicMock()
        mock_composite = MagicMock()
        mock_target = MagicMock()
        mock_binary = MagicMock()

        mock_collection.size.return_value.getInfo.return_value = 10
        mock_collection.median.return_value = mock_composite
        mock_target.gte.return_value = mock_binary

        with (
            patch(f"{_ANALYSIS}._build_region", return_value=mock_region),
            patch(
                f"{_ANALYSIS}._build_collection",
                return_value=mock_collection,
            ),
            patch(
                f"{_ANALYSIS}._resolve_target_image",
                return_value=mock_target,
            ),
            patch(f"{_ANALYSIS}.ee") as mock_ee,
        ):
            mock_pixel_area = MagicMock()
            mock_ee.Image.pixelArea.return_value = mock_pixel_area
            mock_pixel_area.updateMask.return_value = mock_pixel_area
            mock_pixel_area.reduceRegion.return_value.get.return_value.getInfo.return_value = (
                2.5e9
            )
            mock_ee.Reducer.sum.return_value = MagicMock()

            result = self._call(
                server,
                bounding_box=[7.0, 45.5, 8.0, 46.0],
                start_date="2023-01-01",
                end_date="2023-03-31",
                band="NDSI_Snow_Cover",
                threshold=40.0,
            )

        assert "area_km2" in result
        assert result["area_km2"] == 2500.0
        assert result["threshold"] == 40.0
        assert result["operator"] == "gte"

    def test_no_images_returns_error(self, server):
        mock_region = MagicMock()
        mock_collection = MagicMock()
        mock_collection.size.return_value.getInfo.return_value = 0

        with (
            patch(f"{_ANALYSIS}._build_region", return_value=mock_region),
            patch(
                f"{_ANALYSIS}._build_collection",
                return_value=mock_collection,
            ),
        ):
            result = self._call(
                server,
                bounding_box=[7.0, 45.5, 8.0, 46.0],
                start_date="2023-01-01",
                end_date="2023-03-31",
                band="B4",
                threshold=0.3,
            )

        assert "error" in result

    def test_pixel_mask_applied(self, server):
        """Verify collection.map() is called when pixel_mask_band is set."""
        mock_region = MagicMock()
        mock_region.area.return_value.getInfo.return_value = 5e9
        mock_collection = MagicMock()
        mock_composite = MagicMock()
        mock_target = MagicMock()
        mock_binary = MagicMock()
        mock_mapped = MagicMock()

        mock_collection.size.return_value.getInfo.return_value = 10
        mock_collection.map.return_value = mock_mapped
        mock_mapped.median.return_value = mock_composite
        mock_target.gte.return_value = mock_binary

        with (
            patch(f"{_ANALYSIS}._build_region", return_value=mock_region),
            patch(
                f"{_ANALYSIS}._build_collection",
                return_value=mock_collection,
            ),
            patch(
                f"{_ANALYSIS}._resolve_target_image",
                return_value=mock_target,
            ),
            patch(f"{_ANALYSIS}.ee") as mock_ee,
        ):
            mock_pixel_area = MagicMock()
            mock_ee.Image.pixelArea.return_value = mock_pixel_area
            mock_pixel_area.updateMask.return_value = mock_pixel_area
            mock_pixel_area.reduceRegion.return_value.get.return_value.getInfo.return_value = (
                1e9
            )
            mock_ee.Reducer.sum.return_value = MagicMock()

            args = server.ThresholdAreaParams(
                bounding_box=[7.0, 45.5, 8.0, 46.0],
                start_date="2023-01-01",
                end_date="2023-03-31",
                band="NDSI_Snow_Cover",
                threshold=40.0,
                pixel_mask_band="NDSI_Snow_Cover",
                pixel_mask_min=0.0,
                pixel_mask_max=100.0,
            )
            result = server._threshold_area(args)

        mock_collection.map.assert_called_once()
        assert "area_km2" in result

    def test_mcp_tool_wrapper(self, server):
        with patch(
            f"{_ANALYSIS}._threshold_area", return_value={"ok": True}
        ) as mock_fn:
            result = server.threshold_area(
                server.ThresholdAreaParams(
                    bounding_box=[7.0, 45.5, 8.0, 46.0],
                    start_date="2023-01-01",
                    end_date="2023-03-31",
                    band="B4",
                    threshold=0.3,
                )
            )
        mock_fn.assert_called_once()
        assert result == {"ok": True}


# ---------------------------------------------------------------------------
# MultiPeriodParams validation
# ---------------------------------------------------------------------------


class TestMultiPeriodParams:
    """Pydantic validation for MultiPeriodParams."""

    def _make_periods(self, server, n=2):
        return [
            server.DateRange(
                label=f"Period {i}",
                start_date=f"202{i}-01-01",
                end_date=f"202{i}-03-31",
            )
            for i in range(n)
        ]

    def test_valid_params(self, server):
        params = server.MultiPeriodParams(
            bounding_box=[7.0, 45.5, 8.0, 46.0],
            periods=self._make_periods(server, 3),
        )
        assert len(params.periods) == 3

    def test_fewer_than_two_periods_raises(self, server):
        with pytest.raises(ValueError, match="At least two periods"):
            server.MultiPeriodParams(
                bounding_box=[7.0, 45.5, 8.0, 46.0],
                periods=self._make_periods(server, 1),
            )

    def test_threshold_area_requires_threshold(self, server):
        with pytest.raises(ValueError, match="threshold is required"):
            server.MultiPeriodParams(
                bounding_box=[7.0, 45.5, 8.0, 46.0],
                periods=self._make_periods(server, 2),
                analysis="threshold_area",
            )

    def test_threshold_area_with_threshold_is_valid(self, server):
        params = server.MultiPeriodParams(
            bounding_box=[7.0, 45.5, 8.0, 46.0],
            periods=self._make_periods(server, 2),
            analysis="threshold_area",
            threshold=40.0,
            band="NDSI_Snow_Cover",
        )
        assert params.threshold == 40.0

    def test_invalid_analysis_raises(self, server):
        with pytest.raises(ValueError, match="Invalid analysis"):
            server.MultiPeriodParams(
                bounding_box=[7.0, 45.5, 8.0, 46.0],
                periods=self._make_periods(server, 2),
                analysis="not_real",
            )


# ---------------------------------------------------------------------------
# multi_period_analysis tool
# ---------------------------------------------------------------------------


class TestMultiPeriodAnalysis:
    """Tests for the multi_period_analysis tool with mocked GEE."""

    def _make_periods(self, server):
        return [
            server.DateRange(
                label="Winter 2022",
                start_date="2022-01-01",
                end_date="2022-03-31",
            ),
            server.DateRange(
                label="Winter 2023",
                start_date="2023-01-01",
                end_date="2023-03-31",
            ),
        ]

    def test_zonal_stats_analysis(self, server):
        mock_region = MagicMock()
        mock_collection = MagicMock()
        mock_composite = MagicMock()
        mock_target = MagicMock()

        mock_collection.size.return_value.getInfo.return_value = 5
        mock_collection.median.return_value = mock_composite
        mock_target.reduceRegion.return_value.getInfo.return_value = {
            "B4_mean": 1200,
        }

        with (
            patch(f"{_ANALYSIS}._build_region", return_value=mock_region),
            patch(
                f"{_ANALYSIS}._build_collection",
                return_value=mock_collection,
            ),
            patch(
                f"{_ANALYSIS}._resolve_target_image",
                return_value=mock_target,
            ),
            patch(f"{_ANALYSIS}._build_reducer", return_value=MagicMock()),
        ):
            args = server.MultiPeriodParams(
                bounding_box=[7.0, 45.5, 8.0, 46.0],
                periods=self._make_periods(server),
                bands="B4",
            )
            result = server._multi_period_analysis(args)

        assert result["analysis"] == "zonal_stats"
        assert result["period_count"] == 2
        assert len(result["results"]) == 2
        assert result["results"][0]["label"] == "Winter 2022"

    def test_threshold_area_analysis(self, server):
        mock_region = MagicMock()
        mock_collection = MagicMock()
        mock_composite = MagicMock()
        mock_target = MagicMock()
        mock_binary = MagicMock()

        mock_collection.size.return_value.getInfo.return_value = 5
        mock_collection.median.return_value = mock_composite
        mock_target.gte.return_value = mock_binary

        with (
            patch(f"{_ANALYSIS}._build_region", return_value=mock_region),
            patch(
                f"{_ANALYSIS}._build_collection",
                return_value=mock_collection,
            ),
            patch(
                f"{_ANALYSIS}._resolve_target_image",
                return_value=mock_target,
            ),
            patch(f"{_ANALYSIS}.ee") as mock_ee,
        ):
            mock_pixel_area = MagicMock()
            mock_ee.Image.pixelArea.return_value = mock_pixel_area
            mock_pixel_area.updateMask.return_value = mock_pixel_area
            mock_pixel_area.reduceRegion.return_value.get.return_value.getInfo.return_value = (
                1e9
            )
            mock_ee.Reducer.sum.return_value = MagicMock()

            args = server.MultiPeriodParams(
                bounding_box=[7.0, 45.5, 8.0, 46.0],
                periods=self._make_periods(server),
                analysis="threshold_area",
                band="NDSI_Snow_Cover",
                threshold=40.0,
            )
            result = server._multi_period_analysis(args)

        assert result["analysis"] == "threshold_area"
        assert len(result["results"]) == 2
        assert "area_km2" in result["results"][0]

    def test_no_images_for_period(self, server):
        mock_region = MagicMock()
        mock_collection = MagicMock()
        mock_collection.size.return_value.getInfo.return_value = 0

        with (
            patch(f"{_ANALYSIS}._build_region", return_value=mock_region),
            patch(
                f"{_ANALYSIS}._build_collection",
                return_value=mock_collection,
            ),
        ):
            args = server.MultiPeriodParams(
                bounding_box=[7.0, 45.5, 8.0, 46.0],
                periods=self._make_periods(server),
                bands="B4",
            )
            result = server._multi_period_analysis(args)

        assert result["results"][0]["error"] == "No images found."

    def test_daily_mean_temporal_method(self, server):
        """daily_mean maps threshold-area over images then averages."""
        mock_region = MagicMock()
        mock_collection = MagicMock()
        mock_mapped = MagicMock()

        mock_collection.size.return_value.getInfo.return_value = 5
        mock_collection.select.return_value = mock_collection
        mock_collection.map.return_value = mock_mapped
        mock_mapped.map.return_value = mock_mapped
        mock_mapped.aggregate_array.return_value = MagicMock()

        with (
            patch(f"{_ANALYSIS}._build_region", return_value=mock_region),
            patch(
                f"{_ANALYSIS}._build_collection",
                return_value=mock_collection,
            ),
            patch(f"{_ANALYSIS}.ee") as mock_ee,
        ):
            mock_ee.List.return_value.reduce.return_value.getInfo.return_value = 2e9
            mock_ee.Reducer.mean.return_value = MagicMock()

            args = server.MultiPeriodParams(
                bounding_box=[7.0, 45.5, 8.0, 46.0],
                periods=self._make_periods(server),
                analysis="threshold_area",
                band="NDSI_Snow_Cover",
                threshold=40.0,
                temporal_method="daily_mean",
                pixel_mask_band="NDSI_Snow_Cover",
                pixel_mask_min=0.0,
                pixel_mask_max=100.0,
            )
            result = server._multi_period_analysis(args)

        assert result["analysis"] == "threshold_area"
        assert len(result["results"]) == 2
        assert "mean_daily_area_km2" in result["results"][0]
        assert result["results"][0]["mean_daily_area_km2"] == 2000.0
        # pixel mask should have triggered collection.map
        mock_collection.map.assert_called()
        # daily_mean should call aggregate_array on mapped collection
        mock_mapped.aggregate_array.assert_called_with("_daily_area")

    def test_pixel_mask_composite(self, server):
        """Pixel mask .map() is applied in composite path."""
        mock_region = MagicMock()
        mock_collection = MagicMock()
        mock_mapped = MagicMock()
        mock_composite = MagicMock()
        mock_target = MagicMock()
        mock_binary = MagicMock()

        mock_collection.size.return_value.getInfo.return_value = 5
        mock_collection.select.return_value = mock_collection
        mock_collection.map.return_value = mock_mapped
        mock_mapped.median.return_value = mock_composite
        mock_target.gte.return_value = mock_binary

        with (
            patch(f"{_ANALYSIS}._build_region", return_value=mock_region),
            patch(
                f"{_ANALYSIS}._build_collection",
                return_value=mock_collection,
            ),
            patch(
                f"{_ANALYSIS}._resolve_target_image",
                return_value=mock_target,
            ),
            patch(f"{_ANALYSIS}.ee") as mock_ee,
        ):
            mock_pixel_area = MagicMock()
            mock_ee.Image.pixelArea.return_value = mock_pixel_area
            mock_pixel_area.updateMask.return_value = mock_pixel_area
            mock_pixel_area.reduceRegion.return_value.get.return_value.getInfo.return_value = (
                1e9
            )
            mock_ee.Reducer.sum.return_value = MagicMock()

            args = server.MultiPeriodParams(
                bounding_box=[7.0, 45.5, 8.0, 46.0],
                periods=self._make_periods(server),
                analysis="threshold_area",
                band="NDSI_Snow_Cover",
                threshold=40.0,
                temporal_method="composite",
                pixel_mask_band="NDSI_Snow_Cover",
                pixel_mask_min=0.0,
                pixel_mask_max=100.0,
            )
            result = server._multi_period_analysis(args)

        mock_collection.map.assert_called()
        assert "area_km2" in result["results"][0]

    def test_mcp_tool_wrapper(self, server):
        with patch(
            f"{_ANALYSIS}._multi_period_analysis",
            return_value={"ok": True},
        ) as mock_fn:
            result = server.multi_period_analysis(
                server.MultiPeriodParams(
                    bounding_box=[7.0, 45.5, 8.0, 46.0],
                    periods=[
                        server.DateRange(
                            label="P1",
                            start_date="2022-01-01",
                            end_date="2022-03-31",
                        ),
                        server.DateRange(
                            label="P2",
                            start_date="2023-01-01",
                            end_date="2023-03-31",
                        ),
                    ],
                    bands="B4",
                )
            )
        mock_fn.assert_called_once()
        assert result == {"ok": True}
