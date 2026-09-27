import os

from udl.location import resolve_unc, unsafe_location_reason


def no_mapping(path):
    return os.path.abspath(path)


def test_ordinary_path_is_safe(tmp_path):
    assert unsafe_location_reason(str(tmp_path / 'db.sqlite'), env={}, resolver=no_mapping) is None


def test_path_inside_onedrive_is_refused(tmp_path):
    od = tmp_path / 'OneDrive - School'
    reason = unsafe_location_reason(str(od / 'UDL' / 'db.sqlite'),
                                    env={'OneDriveCommercial': str(od)}, resolver=no_mapping)
    assert reason and 'OneDrive' in reason


def test_sibling_folder_with_similar_name_is_not_onedrive(tmp_path):
    env = {'OneDrive': str(tmp_path / 'OneDrive')}
    assert unsafe_location_reason(str(tmp_path / 'OneDriveBackup' / 'db.sqlite'),
                                  env=env, resolver=no_mapping) is None


def test_webdav_sharepoint_mapping_is_refused():
    def to_webdav(path):
        return r'\\school.sharepoint.com@SSL\DavWWWRoot\sites\science\db.sqlite'
    reason = unsafe_location_reason(r'W:\db.sqlite', env={}, resolver=to_webdav)
    assert reason and 'SharePoint' in reason


def test_file_server_folder_named_sharepoint_is_allowed():
    def to_file_server(path):
        return r'\\fs01\SharePoint\Science\db.sqlite'
    assert unsafe_location_reason(r'W:\Science\db.sqlite', env={}, resolver=to_file_server) is None


def test_resolve_unc_leaves_local_paths_alone(tmp_path):
    path = str(tmp_path / 'db.sqlite')
    assert resolve_unc(path) == os.path.abspath(path)
