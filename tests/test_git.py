#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# Copyright (C) 2015-2020 Bitergia
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <http://www.gnu.org/licenses/>.
#
# Authors:
#     Santiago Dueñas <sduenas@bitergia.com>
#     Valerio Cosentino <valcos@bitergia.com>
#     Israel Herraiz <israel.herraiz@bbvadata.com>
#     Jesus M. Gonzalez-Barahona <jgb@gsyc.es>
#     Miguel Ángel Fernández <mafesan@bitergia.com>
#     anveshc05 <anveshc10047@gmail.com>
#     Harshal Mittal <harshalmittal4@gmail.com>
#     Victor Morales <victor.morales@intel.com>
#

import datetime
import os
import shutil
import subprocess
import tempfile
import unittest
import unittest.mock

import dateutil.tz

from grimoirelab_toolkit.datetime import datetime_utcnow

from perceval.backend import BackendCommandArgumentParser, uuid
from perceval.errors import RepositoryError
from perceval.utils import DEFAULT_DATETIME, DEFAULT_LAST_DATETIME
from perceval.backends.core.git import (EmptyRepositoryError,
                                        Git,
                                        GitCommand,
                                        GitParser,
                                        GitRepository)


def git_exec(gitpath, *args, input_data=None):
    """Run a Git command in a repository and return its output.

    The user name and email are set to mocked values, so commands
    that require them, like `commit` or `tag`, can be run in any
    environment.

    :param gitpath: path where the command will be run
    :param args: Git command and its arguments
    :param input_data: data sent to the standard input of the command

    :returns: the output of the command as a string
    """
    cmd = ['git', '-c', 'user.name="mock"',
           '-c', 'user.email="mock@example.com"']
    cmd.extend(args)

    outs = subprocess.check_output(cmd, input=input_data,
                                   stderr=subprocess.STDOUT,
                                   cwd=gitpath, env={'LANG': 'C'})

    return outs.decode('utf-8', errors='surrogateescape').strip()


def create_commit(gitpath, message, filename='newfile'):
    """Create a commit in a working repository and return its hash.

    The content of `filename` is replaced by `message`, so each
    call adds a new change to the repository.

    :param gitpath: path to the working repository
    :param message: message of the commit
    :param filename: name of the file to change

    :returns: the hash of the new commit
    """
    filepath = os.path.join(gitpath, filename)

    with open(filepath, 'w') as f:
        f.write(message)

    git_exec(gitpath, 'add', filepath)
    git_exec(gitpath, 'commit', '-m', message)

    return git_exec(gitpath, 'rev-parse', 'HEAD')


class TestCaseGit(unittest.TestCase):
    """Base case for Git tests"""

    def setUp(self):
        patcher = unittest.mock.patch('os.getenv')
        self.addCleanup(patcher.stop)
        self.mock_getenv = patcher.start()
        self.mock_getenv.return_value = ''


class TestGitBackend(TestCaseGit):
    """Git backend tests"""

    @classmethod
    def setUpClass(cls):
        cls.tmp_path = tempfile.mkdtemp(prefix='perceval_')
        cls.tmp_repo_path = os.path.join(cls.tmp_path, 'repos')
        os.mkdir(cls.tmp_repo_path)

        cls.git_path = os.path.join(cls.tmp_path, 'gittest')
        cls.git_detached_path = os.path.join(cls.tmp_path, 'gitdetached')
        cls.git_empty_path = os.path.join(cls.tmp_path, 'gittestempty')
        cls.git_submodules_path = os.path.join(cls.tmp_path, 'gittest-sub')
        cls.git_top_submodules_path = os.path.join(cls.tmp_path, 'gittest-top-sub')
        cls.git_alternates_path = os.path.join(cls.tmp_path, 'gitalternates')

        data_path = os.path.dirname(os.path.abspath(__file__))
        data_path = os.path.join(data_path, 'data/git')

        repos = [
            ('gittest', cls.git_path),
            ('gitdetached', cls.git_detached_path),
            ('gittestempty', cls.git_empty_path),
            ('gittest-sub', cls.git_submodules_path),
            ('gittest-top-sub', cls.git_top_submodules_path),
            ('gitalternates', cls.git_alternates_path)
        ]

        for repo_name, repo_path in repos:
            tar_path = os.path.join(data_path, repo_name + '.tar.gz')
            subprocess.check_call(['tar', '-xzf', tar_path, '-C', cls.tmp_repo_path])

            origin_path = os.path.join(cls.tmp_repo_path, repo_name)
            git_exec(cls.tmp_path, 'clone', '-q', '--bare', origin_path, repo_path)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp_path)

    def test_initialization(self):
        """Test whether attributes are initializated"""

        git = Git('http://example.com', self.git_path, tag='test')

        self.assertEqual(git.uri, 'http://example.com')
        self.assertEqual(git.gitpath, self.git_path)
        self.assertEqual(git.origin, 'http://example.com')
        self.assertEqual(git.tag, 'test')

        # When tag is empty or None it will be set to
        # the value in uri
        git = Git('http://example.com', self.git_path)
        self.assertEqual(git.origin, 'http://example.com')
        self.assertEqual(git.tag, 'http://example.com')

        git = Git('http://example.com', self.git_path, tag='')
        self.assertEqual(git.origin, 'http://example.com')
        self.assertEqual(git.tag, 'http://example.com')

    def test_has_archiving(self):
        """Test if it returns False when has_archiving is called"""

        self.assertEqual(Git.has_archiving(), False)

    def test_has_resuming(self):
        """Test if it returns True when has_resuming is called"""

        self.assertEqual(Git.has_resuming(), True)

    def test_metadata(self):
        """Test that the offset metadata is the commit from the item"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        git = Git(self.git_path, new_path)
        commits = [commit for commit in git.fetch()]

        for commit in commits:
            self.assertEqual(commit['offset'], commit['data']['commit'])

        shutil.rmtree(new_path)

    def test_fetch_submodules(self):
        """Test whether repositories with submodules are correctly fetched"""

        new_path_top = os.path.join(self.tmp_path, 'topgit')
        new_path_sub = os.path.join(self.tmp_path, 'subgit')
        top = Git(self.git_top_submodules_path, new_path_top)
        sub = Git(self.git_submodules_path, new_path_sub)

        t_commits = [commit for commit in top.fetch()]
        s_commits = [commit for commit in sub.fetch()]

        self.assertEqual(len(t_commits), 9)
        self.assertEqual(len(s_commits), 10)

        shutil.rmtree(new_path_top)
        shutil.rmtree(new_path_sub)

    def test_fetch(self):
        """Test whether commits are fetched from a Git repository"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        git = Git(self.git_path, new_path)
        commits = [commit for commit in git.fetch()]

        expected = [('bc57a9209f096a130dcc5ba7089a8663f758a703', 1344965413.0),
                    ('87783129c3f00d2c81a3a8e585eb86a47e39891a', 1344965535.0),
                    ('7debcf8a2f57f86663809c58b5c07a398be7674c', 1344965607.0),
                    ('c0d66f92a95e31c77be08dc9d0f11a16715d1885', 1344965702.0),
                    ('c6ba8f7a1058db3e6b4bc6f1090e932b107605fb', 1344966351.0),
                    ('589bb080f059834829a2a5955bebfd7c2baa110a', 1344967441.0),
                    ('ce8e0b86a1e9877f42fe9453ede418519115f367', 1392185269.0),
                    ('51a3b654f252210572297f47597b31527c475fb8', 1392185366.0),
                    ('456a68ee1407a77f3e804a30dff245bb6c6b872f', 1392185439.0)]

        self.assertEqual(len(commits), len(expected))

        for x in range(len(commits)):
            expected_uuid = uuid(self.git_path, expected[x][0])
            commit = commits[x]
            self.assertEqual(commit['data']['commit'], expected[x][0])
            self.assertEqual(commit['origin'], self.git_path)
            self.assertEqual(commit['uuid'], expected_uuid)
            self.assertEqual(commit['updated_on'], expected[x][1])
            self.assertEqual(commit['category'], 'commit')
            self.assertEqual(commit['tag'], self.git_path)

        shutil.rmtree(new_path)

    def test_search_fields(self):
        """Test whether the search_fields is properly set"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        git = Git(self.git_path, new_path)
        commits = [commit for commit in git.fetch()]

        for commit in commits:
            self.assertEqual(git.metadata_id(commit['data']), commit['search_fields']['item_id'])

        shutil.rmtree(new_path)

    def test_fetch_till_date(self):
        """Test whether commits are fetched from a Git repository before the given date"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        to_date = datetime.datetime(2014, 2, 11, 22, 7, 49)
        git = Git(self.git_path, new_path)
        commits = [commit for commit in git.fetch(to_date=to_date)]

        expected = [('bc57a9209f096a130dcc5ba7089a8663f758a703', 1344965413.0),
                    ('87783129c3f00d2c81a3a8e585eb86a47e39891a', 1344965535.0),
                    ('7debcf8a2f57f86663809c58b5c07a398be7674c', 1344965607.0),
                    ('c0d66f92a95e31c77be08dc9d0f11a16715d1885', 1344965702.0),
                    ('c6ba8f7a1058db3e6b4bc6f1090e932b107605fb', 1344966351.0),
                    ('589bb080f059834829a2a5955bebfd7c2baa110a', 1344967441.0)]

        self.assertEqual(len(commits), len(expected))

        for x in range(len(commits)):
            expected_uuid = uuid(self.git_path, expected[x][0])
            commit = commits[x]
            self.assertEqual(commit['data']['commit'], expected[x][0])
            self.assertEqual(commit['origin'], self.git_path)
            self.assertEqual(commit['uuid'], expected_uuid)
            self.assertEqual(commit['updated_on'], expected[x][1])
            self.assertEqual(commit['category'], 'commit')
            self.assertEqual(commit['tag'], self.git_path)

        # Test it using a datetime that includes the timezone
        to_date = datetime.datetime(2012, 8, 14, 14, 30, 00,
                                    tzinfo=dateutil.tz.tzoffset(None, -36000))
        git = Git(self.git_path, new_path)
        commits = [commit for commit in git.fetch(to_date=to_date)]

        self.assertEqual(len(commits), len(expected))

        for x in range(len(commits)):
            expected_uuid = uuid(self.git_path, expected[x][0])
            commit = commits[x]
            self.assertEqual(commit['data']['commit'], expected[x][0])
            self.assertEqual(commit['origin'], self.git_path)
            self.assertEqual(commit['uuid'], expected_uuid)
            self.assertEqual(commit['updated_on'], expected[x][1])
            self.assertEqual(commit['category'], 'commit')
            self.assertEqual(commit['tag'], self.git_path)

        shutil.rmtree(new_path)

    def test_fetch_since_date(self):
        """Test whether commits are fetched from a Git repository since the given date"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        from_date = datetime.datetime(2014, 2, 11, 22, 7, 49)
        git = Git(self.git_path, new_path)
        commits = [commit for commit in git.fetch(from_date=from_date)]

        expected = [('ce8e0b86a1e9877f42fe9453ede418519115f367', 1392185269.0),
                    ('51a3b654f252210572297f47597b31527c475fb8', 1392185366.0),
                    ('456a68ee1407a77f3e804a30dff245bb6c6b872f', 1392185439.0)]

        self.assertEqual(len(commits), len(expected))

        for x in range(len(commits)):
            expected_uuid = uuid(self.git_path, expected[x][0])
            commit = commits[x]
            self.assertEqual(commit['data']['commit'], expected[x][0])
            self.assertEqual(commit['origin'], self.git_path)
            self.assertEqual(commit['uuid'], expected_uuid)
            self.assertEqual(commit['updated_on'], expected[x][1])
            self.assertEqual(commit['category'], 'commit')
            self.assertEqual(commit['tag'], self.git_path)

        # Test it using a datetime that includes the timezone
        from_date = datetime.datetime(2012, 8, 14, 14, 30, 00,
                                      tzinfo=dateutil.tz.tzoffset(None, -36000))
        git = Git(self.git_path, new_path)
        commits = [commit for commit in git.fetch(from_date=from_date)]

        self.assertEqual(len(commits), len(expected))

        for x in range(len(commits)):
            expected_uuid = uuid(self.git_path, expected[x][0])
            commit = commits[x]
            self.assertEqual(commit['data']['commit'], expected[x][0])
            self.assertEqual(commit['origin'], self.git_path)
            self.assertEqual(commit['uuid'], expected_uuid)
            self.assertEqual(commit['updated_on'], expected[x][1])
            self.assertEqual(commit['category'], 'commit')
            self.assertEqual(commit['tag'], self.git_path)

        shutil.rmtree(new_path)

    def test_fetch_between_dates(self):
        """Test whether commits are fetched between given start and end dates"""
        new_path = os.path.join(self.tmp_path, 'newgit')

        from_date = datetime.datetime(2012, 8, 14, 17, 34, 0)
        to_date = datetime.datetime(2014, 2, 11, 22, 7, 49)
        git = Git(self.git_path, new_path)
        commits = [commit for commit in git.fetch(from_date=from_date, to_date=to_date)]

        expected = [('c0d66f92a95e31c77be08dc9d0f11a16715d1885', 1344965702.0),
                    ('c6ba8f7a1058db3e6b4bc6f1090e932b107605fb', 1344966351.0),
                    ('589bb080f059834829a2a5955bebfd7c2baa110a', 1344967441.0)]

        self.assertEqual(len(commits), len(expected))

        for x in range(len(commits)):
            expected_uuid = uuid(self.git_path, expected[x][0])
            commit = commits[x]
            self.assertEqual(commit['data']['commit'], expected[x][0])
            self.assertEqual(commit['origin'], self.git_path)
            self.assertEqual(commit['uuid'], expected_uuid)
            self.assertEqual(commit['updated_on'], expected[x][1])
            self.assertEqual(commit['category'], 'commit')
            self.assertEqual(commit['tag'], self.git_path)

        # Test it using a datetime that includes the timezone
        from_date = datetime.datetime(2012, 8, 14, 7, 34, 00,
                                      tzinfo=dateutil.tz.tzoffset(None, -36000))
        to_date = datetime.datetime(2012, 8, 14, 14, 30, 00,
                                    tzinfo=dateutil.tz.tzoffset(None, -36000))
        git = Git(self.git_path, new_path)
        commits = [commit for commit in git.fetch(from_date=from_date, to_date=to_date)]

        self.assertEqual(len(commits), len(expected))

        for x in range(len(commits)):
            expected_uuid = uuid(self.git_path, expected[x][0])
            commit = commits[x]
            self.assertEqual(commit['data']['commit'], expected[x][0])
            self.assertEqual(commit['origin'], self.git_path)
            self.assertEqual(commit['uuid'], expected_uuid)
            self.assertEqual(commit['updated_on'], expected[x][1])
            self.assertEqual(commit['category'], 'commit')
            self.assertEqual(commit['tag'], self.git_path)

        shutil.rmtree(new_path)

    def test_fetch_branch(self):
        """Test whether commits are fetched from a Git repository for a given branch"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        from_date = datetime.datetime(2014, 2, 11, 22, 7, 49)
        git = Git(self.git_path, new_path)
        # Let's fetch master
        commits = [commit for commit in git.fetch(branches=['master'])]

        expected = ['bc57a9209f096a130dcc5ba7089a8663f758a703',
                    '87783129c3f00d2c81a3a8e585eb86a47e39891a',
                    '7debcf8a2f57f86663809c58b5c07a398be7674c',
                    'c0d66f92a95e31c77be08dc9d0f11a16715d1885',
                    'c6ba8f7a1058db3e6b4bc6f1090e932b107605fb',
                    '589bb080f059834829a2a5955bebfd7c2baa110a',
                    'ce8e0b86a1e9877f42fe9453ede418519115f367',
                    '51a3b654f252210572297f47597b31527c475fb8',
                    '456a68ee1407a77f3e804a30dff245bb6c6b872f']

        self.assertEqual(len(commits), len(expected))

        for x in range(len(commits)):
            expected_uuid = uuid(self.git_path, expected[x])
            commit = commits[x]
            self.assertEqual(commit['data']['commit'], expected[x])
            self.assertEqual(commit['origin'], self.git_path)
            self.assertEqual(commit['uuid'], expected_uuid)
            self.assertEqual(commit['category'], 'commit')
            self.assertEqual(commit['tag'], self.git_path)

        # Now let's fetch lzp
        commits = [commit for commit in git.fetch(branches=['lzp'])]

        expected = ['bc57a9209f096a130dcc5ba7089a8663f758a703',
                    '87783129c3f00d2c81a3a8e585eb86a47e39891a',
                    '7debcf8a2f57f86663809c58b5c07a398be7674c',
                    'c0d66f92a95e31c77be08dc9d0f11a16715d1885',
                    'c6ba8f7a1058db3e6b4bc6f1090e932b107605fb',
                    '589bb080f059834829a2a5955bebfd7c2baa110a',
                    '51a3b654f252210572297f47597b31527c475fb8']

        self.assertEqual(len(commits), len(expected))

        for x in range(len(commits)):
            expected_uuid = uuid(self.git_path, expected[x])
            commit = commits[x]
            self.assertEqual(commit['data']['commit'], expected[x])
            self.assertEqual(commit['origin'], self.git_path)
            self.assertEqual(commit['uuid'], expected_uuid)
            self.assertEqual(commit['category'], 'commit')
            self.assertEqual(commit['tag'], self.git_path)

        # Now, let's fech master and lzp
        commits = [commit for commit in git.fetch(branches=['master', 'lzp'])]

        expected = ['bc57a9209f096a130dcc5ba7089a8663f758a703',
                    '87783129c3f00d2c81a3a8e585eb86a47e39891a',
                    '7debcf8a2f57f86663809c58b5c07a398be7674c',
                    'c0d66f92a95e31c77be08dc9d0f11a16715d1885',
                    'c6ba8f7a1058db3e6b4bc6f1090e932b107605fb',
                    '589bb080f059834829a2a5955bebfd7c2baa110a',
                    'ce8e0b86a1e9877f42fe9453ede418519115f367',
                    '51a3b654f252210572297f47597b31527c475fb8',
                    '456a68ee1407a77f3e804a30dff245bb6c6b872f']

        self.assertEqual(len(commits), len(expected))

        for x in range(len(commits)):
            expected_uuid = uuid(self.git_path, expected[x])
            commit = commits[x]
            self.assertEqual(commit['data']['commit'], expected[x])
            self.assertEqual(commit['origin'], self.git_path)
            self.assertEqual(commit['uuid'], expected_uuid)
            self.assertEqual(commit['category'], 'commit')
            self.assertEqual(commit['tag'], self.git_path)

        # Now, let's fetch None, which means "all commits"
        commits = [commit for commit in git.fetch(branches=None)]

        expected = ['bc57a9209f096a130dcc5ba7089a8663f758a703',
                    '87783129c3f00d2c81a3a8e585eb86a47e39891a',
                    '7debcf8a2f57f86663809c58b5c07a398be7674c',
                    'c0d66f92a95e31c77be08dc9d0f11a16715d1885',
                    'c6ba8f7a1058db3e6b4bc6f1090e932b107605fb',
                    '589bb080f059834829a2a5955bebfd7c2baa110a',
                    'ce8e0b86a1e9877f42fe9453ede418519115f367',
                    '51a3b654f252210572297f47597b31527c475fb8',
                    '456a68ee1407a77f3e804a30dff245bb6c6b872f']

        self.assertEqual(len(commits), len(expected))

        for x in range(len(commits)):
            expected_uuid = uuid(self.git_path, expected[x])
            commit = commits[x]
            self.assertEqual(commit['data']['commit'], expected[x])
            self.assertEqual(commit['origin'], self.git_path)
            self.assertEqual(commit['uuid'], expected_uuid)
            self.assertEqual(commit['category'], 'commit')
            self.assertEqual(commit['tag'], self.git_path)

        # Now, let's fetch [], which means "no commits"
        commits = [commit for commit in git.fetch(branches=[])]

        expected = []

        self.assertEqual(len(commits), len(expected))

        shutil.rmtree(new_path)

    def test_fetch_empty_log(self):
        """Test whether it parsers an empty log"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        from_date = datetime.datetime(2020, 1, 1, 1, 1, 1)
        git = Git(self.git_path, new_path)
        commits = [commit for commit in git.fetch(from_date=from_date)]

        self.assertListEqual(commits, [])

        to_date = datetime.datetime(1970, 1, 1, 1, 1, 1)
        git = Git(self.git_path, new_path)
        commits = [commit for commit in git.fetch(to_date=to_date)]

        self.assertListEqual(commits, [])

        shutil.rmtree(new_path)

    def test_fetch_from_detached_repository(self):
        """Test whether commits are fetched from a repository in detached state"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        git = Git(self.git_detached_path, new_path)
        commits = [commit for commit in git.fetch()]

        expected = [('bc57a9209f096a130dcc5ba7089a8663f758a703', 1344965413.0),
                    ('87783129c3f00d2c81a3a8e585eb86a47e39891a', 1344965535.0),
                    ('7debcf8a2f57f86663809c58b5c07a398be7674c', 1344965607.0),
                    ('c0d66f92a95e31c77be08dc9d0f11a16715d1885', 1344965702.0),
                    ('c6ba8f7a1058db3e6b4bc6f1090e932b107605fb', 1344966351.0),
                    ('589bb080f059834829a2a5955bebfd7c2baa110a', 1344967441.0),
                    ('ce8e0b86a1e9877f42fe9453ede418519115f367', 1392185269.0),
                    ('51a3b654f252210572297f47597b31527c475fb8', 1392185366.0),
                    ('456a68ee1407a77f3e804a30dff245bb6c6b872f', 1392185439.0)]

        self.assertEqual(len(commits), len(expected))

        for x in range(len(commits)):
            expected_uuid = uuid(self.git_detached_path, expected[x][0])
            commit = commits[x]
            self.assertEqual(commit['data']['commit'], expected[x][0])
            self.assertEqual(commit['origin'], self.git_detached_path)
            self.assertEqual(commit['uuid'], expected_uuid)
            self.assertEqual(commit['updated_on'], expected[x][1])
            self.assertEqual(commit['category'], 'commit')
            self.assertEqual(commit['tag'], self.git_detached_path)

        shutil.rmtree(new_path)

    def test_fetch_from_empty_repository(self):
        """Test whether it parses from empty repository"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        git = Git(self.git_empty_path, new_path)
        commits = [commit for commit in git.fetch()]

        self.assertListEqual(commits, [])

        shutil.rmtree(new_path)

    def test_fetch_latest_items(self):
        """Test whether latest commits are fetched from a Git repository"""

        origin_path = os.path.join(self.tmp_repo_path, 'gittest')
        working_dirpath = os.path.join(self.tmp_path, 'editgit')
        new_path = os.path.join(self.tmp_path, 'newgit')
        new_file = os.path.join(working_dirpath, 'newfile')

        shutil.copytree(origin_path, working_dirpath)

        git = Git(working_dirpath, new_path)
        commits = [commit for commit in git.fetch(latest_items=True)]

        # Count the number of commits before adding some new
        expected = [('bc57a9209f096a130dcc5ba7089a8663f758a703', 1344965413.0),
                    ('87783129c3f00d2c81a3a8e585eb86a47e39891a', 1344965535.0),
                    ('7debcf8a2f57f86663809c58b5c07a398be7674c', 1344965607.0),
                    ('c0d66f92a95e31c77be08dc9d0f11a16715d1885', 1344965702.0),
                    ('c6ba8f7a1058db3e6b4bc6f1090e932b107605fb', 1344966351.0),
                    ('589bb080f059834829a2a5955bebfd7c2baa110a', 1344967441.0),
                    ('ce8e0b86a1e9877f42fe9453ede418519115f367', 1392185269.0),
                    ('51a3b654f252210572297f47597b31527c475fb8', 1392185366.0),
                    ('456a68ee1407a77f3e804a30dff245bb6c6b872f', 1392185439.0)]

        self.assertEqual(len(commits), len(expected))

        for x in range(len(commits)):
            expected_uuid = uuid(working_dirpath, expected[x][0])
            commit = commits[x]
            self.assertEqual(commit['data']['commit'], expected[x][0])
            self.assertEqual(commit['origin'], working_dirpath)
            self.assertEqual(commit['uuid'], expected_uuid)
            self.assertEqual(commit['updated_on'], expected[x][1])
            self.assertEqual(commit['category'], 'commit')
            self.assertEqual(commit['tag'], working_dirpath)

        # Create some new commits
        git_exec(working_dirpath, 'checkout', '-b', 'mybranch')

        with open(new_file, 'w') as f:
            f.write("Testing sync method")

        git_exec(working_dirpath, 'add', new_file)
        git_exec(working_dirpath, 'commit', '-m', 'Testing sync')
        git_exec(working_dirpath, 'rm', new_file)
        git_exec(working_dirpath, 'commit', '-m', 'Removing testing file for sync')

        # Two new commits should have been fetched
        commits = [commit for commit in git.fetch(latest_items=True)]
        self.assertEqual(len(commits), 2)

        # Remove 'lzp' branch and check that the number of new commits is 0
        git_exec(working_dirpath, 'branch', '-D', 'lzp')

        commits = [commit for commit in git.fetch(latest_items=True)]
        self.assertEqual(len(commits), 0)

        # Cleanup
        shutil.rmtree(working_dirpath)
        shutil.rmtree(new_path)

    def test_fetch_latest_items_from_empty_repository(self):
        """Test whether it fetches no items from an empty repository"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        git = Git(self.git_empty_path, new_path)

        # First time, latest items are fetched using 'git log'
        commits = [commit for commit in git.fetch(latest_items=True)]
        self.assertListEqual(commits, [])

        # Further times, latest items are fetched using 'git fetch-pack'
        # and 'git show'
        commits = [commit for commit in git.fetch(latest_items=True)]
        self.assertListEqual(commits, [])

        shutil.rmtree(new_path)

    def test_fetch_no_update(self):
        """Test whether new commits aren't fetched when no_update flag is set"""

        origin_path = os.path.join(self.tmp_repo_path, 'gittest')
        working_dirpath = os.path.join(self.tmp_path, 'editgit')
        new_path = os.path.join(self.tmp_path, 'newgit')
        new_file = os.path.join(working_dirpath, 'newfile')

        shutil.copytree(origin_path, working_dirpath)

        git = Git(working_dirpath, new_path)
        commits = [commit for commit in git.fetch()]

        # Count the number of commits before adding some new
        expected = [('bc57a9209f096a130dcc5ba7089a8663f758a703', 1344965413.0),
                    ('87783129c3f00d2c81a3a8e585eb86a47e39891a', 1344965535.0),
                    ('7debcf8a2f57f86663809c58b5c07a398be7674c', 1344965607.0),
                    ('c0d66f92a95e31c77be08dc9d0f11a16715d1885', 1344965702.0),
                    ('c6ba8f7a1058db3e6b4bc6f1090e932b107605fb', 1344966351.0),
                    ('589bb080f059834829a2a5955bebfd7c2baa110a', 1344967441.0),
                    ('ce8e0b86a1e9877f42fe9453ede418519115f367', 1392185269.0),
                    ('51a3b654f252210572297f47597b31527c475fb8', 1392185366.0),
                    ('456a68ee1407a77f3e804a30dff245bb6c6b872f', 1392185439.0)]

        self.assertEqual(len(commits), len(expected))

        for x in range(len(commits)):
            expected_uuid = uuid(working_dirpath, expected[x][0])
            commit = commits[x]
            self.assertEqual(commit['data']['commit'], expected[x][0])
            self.assertEqual(commit['origin'], working_dirpath)
            self.assertEqual(commit['uuid'], expected_uuid)
            self.assertEqual(commit['updated_on'], expected[x][1])
            self.assertEqual(commit['category'], 'commit')
            self.assertEqual(commit['tag'], working_dirpath)

        # Create some new commits
        git_exec(working_dirpath, 'checkout', '-b', 'mybranch')

        with open(new_file, 'w') as f:
            f.write("Testing sync method")

        git_exec(working_dirpath, 'add', new_file)
        git_exec(working_dirpath, 'commit', '-m', 'Testing sync')
        git_exec(working_dirpath, 'rm', new_file)
        git_exec(working_dirpath, 'commit', '-m', 'Removing testing file for sync')

        # Two new commits are added to the repo but are not fetched
        commits = [commit for commit in git.fetch(no_update=True)]
        self.assertEqual(len(commits), 9)

        commits = [commit for commit in git.fetch()]
        self.assertEqual(len(commits), 11)

        # Cleanup
        shutil.rmtree(working_dirpath)
        shutil.rmtree(new_path)

    def test_fetch_from_file(self):
        """Test whether commits are fetched from a Git log file"""

        git = Git('http://example.com.git', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data/git/git_log.txt'))
        commits = [commit for commit in git.fetch()]

        expected = [('456a68ee1407a77f3e804a30dff245bb6c6b872f', 1392185439.0),
                    ('51a3b654f252210572297f47597b31527c475fb8', 1392185366.0),
                    ('ce8e0b86a1e9877f42fe9453ede418519115f367', 1392185269.0),
                    ('589bb080f059834829a2a5955bebfd7c2baa110a', 1344967441.0),
                    ('c6ba8f7a1058db3e6b4bc6f1090e932b107605fb', 1344966351.0),
                    ('c0d66f92a95e31c77be08dc9d0f11a16715d1885', 1344965702.0),
                    ('7debcf8a2f57f86663809c58b5c07a398be7674c', 1344965607.0),
                    ('87783129c3f00d2c81a3a8e585eb86a47e39891a', 1344965535.0),
                    ('bc57a9209f096a130dcc5ba7089a8663f758a703', 1344965413.0),
                    ('49345fe87bd1dfad7e682f6554f7472c5576a8c7', 1515508249.0)]

        self.assertEqual(len(commits), len(expected))

        for x in range(len(commits)):
            expected_uuid = uuid('http://example.com.git', expected[x][0])
            commit = commits[x]
            self.assertEqual(commit['data']['commit'], expected[x][0])
            self.assertEqual(commit['origin'], 'http://example.com.git')
            self.assertEqual(commit['uuid'], expected_uuid)
            self.assertEqual(commit['updated_on'], expected[x][1])
            self.assertEqual(commit['category'], 'commit')
            self.assertEqual(commit['tag'], 'http://example.com.git')

    def test_fetch_recovery_from_repo(self):
        """Test whether recovery from a commits in first execution works"""

        origin_path = os.path.join(self.tmp_repo_path, 'gittest')
        working_dirpath = os.path.join(self.tmp_path, 'editgit')
        new_path = os.path.join(self.tmp_path, 'newgit')

        shutil.copytree(origin_path, working_dirpath)

        git = Git(working_dirpath, new_path)
        commits = [commit for commit in git.fetch()]

        # Count the number of commits before adding some new
        expected = [('bc57a9209f096a130dcc5ba7089a8663f758a703', 1344965413.0),
                    ('87783129c3f00d2c81a3a8e585eb86a47e39891a', 1344965535.0),
                    ('7debcf8a2f57f86663809c58b5c07a398be7674c', 1344965607.0),
                    ('c0d66f92a95e31c77be08dc9d0f11a16715d1885', 1344965702.0),
                    ('c6ba8f7a1058db3e6b4bc6f1090e932b107605fb', 1344966351.0),
                    ('589bb080f059834829a2a5955bebfd7c2baa110a', 1344967441.0),
                    ('ce8e0b86a1e9877f42fe9453ede418519115f367', 1392185269.0),
                    ('51a3b654f252210572297f47597b31527c475fb8', 1392185366.0),
                    ('456a68ee1407a77f3e804a30dff245bb6c6b872f', 1392185439.0)]

        self.assertEqual(len(commits), len(expected))

        for x in range(len(commits)):
            expected_uuid = uuid(working_dirpath, expected[x][0])
            commit = commits[x]
            self.assertEqual(commit['uuid'], expected_uuid)
            self.assertEqual(commit['data']['commit'], expected[x][0])

        # Check we can recover from a commit
        from_commit = 'c6ba8f7a1058db3e6b4bc6f1090e932b107605fb'
        commits_recovery = [commit for commit in git.fetch(recovery_commit=from_commit)]

        expected_recovery = expected[4:]

        self.assertEqual(len(commits_recovery), len(expected_recovery))

        for x in range(len(commits_recovery)):
            expected_uuid = uuid(working_dirpath, expected_recovery[x][0])
            commit = commits_recovery[x]
            self.assertEqual(commit['uuid'], expected_uuid)
            self.assertEqual(commit['data']['commit'], expected_recovery[x][0])

        # Cleanup
        shutil.rmtree(working_dirpath)
        shutil.rmtree(new_path)

    def test_fetch_recovery_from_packs(self):
        """Test whether recovery from a commits in a repo with packs works"""

        origin_path = os.path.join(self.tmp_repo_path, 'gittest')
        working_dirpath = os.path.join(self.tmp_path, 'editgit')
        new_path = os.path.join(self.tmp_path, 'newgit')
        new_file = os.path.join(working_dirpath, 'newfile')

        shutil.copytree(origin_path, working_dirpath)

        git = Git(working_dirpath, new_path)
        _ = [commit for commit in git.fetch()]

        # Create some new commits
        git_exec(working_dirpath, 'checkout', '-b', 'mybranch')

        with open(new_file, 'w') as f:
            f.write("Testing sync method")

        git_exec(working_dirpath, 'add', new_file)
        git_exec(working_dirpath, 'commit', '-m', 'Testing sync')
        git_exec(working_dirpath, 'rm', new_file)
        git_exec(working_dirpath, 'commit', '-m', 'Removing testing file for sync')

        # Two new commits should have been fetched
        commits = [commit for commit in git.fetch(latest_items=True)]
        self.assertEqual(len(commits), 2)

        # Check if we can recover from the last packfile
        from_commit = commits[0]['data']['commit']
        commits_recovery = [commit for commit in git.fetch(recovery_commit=from_commit)]
        self.assertEqual(len(commits_recovery), 2)
        self.assertEqual(commits_recovery[0]['uuid'], commits[0]['uuid'])
        self.assertEqual(commits_recovery[1]['uuid'], commits[1]['uuid'])

        # Cleanup
        shutil.rmtree(working_dirpath)
        shutil.rmtree(new_path)

    def test_git_parser(self):
        """Test if the static method parses a git log file"""

        commits = Git.parse_git_log_from_file(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                           "data/git/git_log.txt"))
        result = [commit['commit'] for commit in commits]

        expected = ['456a68ee1407a77f3e804a30dff245bb6c6b872f',
                    '51a3b654f252210572297f47597b31527c475fb8',
                    'ce8e0b86a1e9877f42fe9453ede418519115f367',
                    '589bb080f059834829a2a5955bebfd7c2baa110a',
                    'c6ba8f7a1058db3e6b4bc6f1090e932b107605fb',
                    'c0d66f92a95e31c77be08dc9d0f11a16715d1885',
                    '7debcf8a2f57f86663809c58b5c07a398be7674c',
                    '87783129c3f00d2c81a3a8e585eb86a47e39891a',
                    'bc57a9209f096a130dcc5ba7089a8663f758a703',
                    '49345fe87bd1dfad7e682f6554f7472c5576a8c7']

        self.assertListEqual(result, expected)

    def test_git_encoding_error(self):
        """Test if encoding errors are escaped when a git log is parsed"""

        commits = Git.parse_git_log_from_file(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                           "data/git/git_bad_encoding.txt"))
        result = [commit for commit in commits]

        self.assertEqual(len(result), 1)

        commit = result[0]
        self.assertEqual(commit['commit'], 'cb24e4f2f7b2a7f3450bfb15d1cbaa97371e93fb')
        self.assertEqual(commit['message'],
                         'Calling \udc93Open Type\udc94 (CTRL+SHIFT+T) after startup - performance improvement.')

    def test_git_cr_error(self):
        """Test if mislocated carriage return chars do not break lines

        In some commit messages, carriage return characters (\r) are found
        in weird places. They should not be misconsidered as end of line.

        Before fixing, this test raises an exception:
        "perceval.errors.ParseError: commit expected on line 10"

        """
        commits = Git.parse_git_log_from_file(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                           "data/git/git_bad_cr.txt"))
        result = [commit for commit in commits]
        self.assertEqual(len(result), 1)

    def test_git_parser_from_iter(self):
        """Test if the static method parses a git log from a repository"""

        repo = GitRepository(self.git_path, self.git_path)
        commits = Git.parse_git_log_from_iter(repo.log())
        result = [commit['commit'] for commit in commits]

        expected = ['bc57a9209f096a130dcc5ba7089a8663f758a703',
                    '87783129c3f00d2c81a3a8e585eb86a47e39891a',
                    '7debcf8a2f57f86663809c58b5c07a398be7674c',
                    'c0d66f92a95e31c77be08dc9d0f11a16715d1885',
                    'c6ba8f7a1058db3e6b4bc6f1090e932b107605fb',
                    '589bb080f059834829a2a5955bebfd7c2baa110a',
                    'ce8e0b86a1e9877f42fe9453ede418519115f367',
                    '51a3b654f252210572297f47597b31527c475fb8',
                    '456a68ee1407a77f3e804a30dff245bb6c6b872f']

        self.assertListEqual(result, expected)

    def test_filename_brackets(self):
        """Test if filenames with brackets are correctly parsed"""

        commits = Git.parse_git_log_from_file(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                           "data/git/git_log_brackets.txt"))

        result = [commit for commit in commits]

        self.assertEqual(len(result), 1)

        commit = result[0]
        self.assertEqual(commit['commit'], 'd79655db20a9d5321bf9c95f5ca53bd62fe3d652')

        files = commit['files']
        self.assertEqual(len(files), 1)

        expected_file = {
            'action': 'A',
            'added': '0',
            'file': 'a/{{ folderName }}.yml.hbs',
            'indexes': ['0000000', 'e69de29'],
            'modes': ['000000', '100644'],
            'removed': '0'
        }
        file = files[0]
        self.assertDictEqual(file, expected_file)


class TestGitBackendRemovedCommits(TestCaseGit):
    """Git backend tests for commits removed from the repository"""

    @classmethod
    def setUpClass(cls):
        cls.tmp_path = tempfile.mkdtemp(prefix='perceval_')

        data_path = os.path.dirname(os.path.abspath(__file__))
        tar_path = os.path.join(data_path, 'data/git/gittest.tar.gz')
        subprocess.check_call(['tar', '-xzf', tar_path, '-C', cls.tmp_path])

        cls.origin_path = os.path.join(cls.tmp_path, 'gittest')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp_path)

    def setUp(self):
        super().setUp()

        # The working copy acts as the remote repository
        self.working_dirpath = os.path.join(self.tmp_path, 'editgit')
        self.git_path = os.path.join(self.tmp_path, 'newgit')

        shutil.copytree(self.origin_path, self.working_dirpath)
        self.addCleanup(shutil.rmtree, self.working_dirpath)
        self.addCleanup(shutil.rmtree, self.git_path, ignore_errors=True)

        # The first time, the repository is cloned and
        # all its commits are fetched
        self.git = Git(self.working_dirpath, self.git_path)
        self.initial_commits = self.fetch_latest_items()

    def fetch_latest_items(self, track_removed=True):
        """Fetch the latest commits from the working repository"""

        commits = self.git.fetch(latest_items=True,
                                 track_removed=track_removed)
        return [commit for commit in commits]

    def amend_new_commit(self):
        """Create and fetch a commit in a new branch, and amend it later"""

        git_exec(self.working_dirpath, 'checkout', '-b', 'mybranch')
        original_commit = create_commit(self.working_dirpath, 'Testing removed commits')

        commits = self.fetch_latest_items()
        self.assertEqual(len(commits), 1)
        self.assertEqual(commits[0]['data']['commit'], original_commit)
        self.assertEqual(commits[0]['category'], 'commit')

        git_exec(self.working_dirpath, 'commit', '--amend', '-m', 'Testing removed commits (amended)')
        amended_commit = git_exec(self.working_dirpath, 'rev-parse', 'HEAD')

        return original_commit, amended_commit

    def test_initial_fetch(self):
        """Test whether no removed commits are fetched the first time"""

        self.assertEqual(len(self.initial_commits), 9)

        for commit in self.initial_commits:
            self.assertEqual(commit['category'], 'commit')

        self.assertEqual(self.git.summary.fetched, 9)
        self.assertEqual(self.git.summary.removed, 0)

    def test_track_removed_on_first_fetch(self):
        """Test whether it logs that removed commits are not tracked when the repository is cloned"""

        git_path = os.path.join(self.tmp_path, 'firstgit')
        self.addCleanup(shutil.rmtree, git_path, ignore_errors=True)

        git = Git(self.working_dirpath, git_path)

        with self.assertLogs('perceval.backends.core.git', level='INFO') as cm:
            commits = [commit for commit in git.fetch(latest_items=True, track_removed=True)]

        self.assertEqual(len(commits), 9)

        expected = ("INFO:perceval.backends.core.git:"
                    "Removed commits not tracked in '{}' git repository; "
                    "not available when the repository is cloned for the first time").format(self.working_dirpath)
        self.assertIn(expected, cm.output)

    def test_removed_commit_item(self):
        """Test the contents of the items of removed commits"""

        git_exec(self.working_dirpath, 'checkout', '-b', 'mybranch')
        removed_commit = create_commit(self.working_dirpath, 'Testing removed commits')

        commits = self.fetch_latest_items()
        self.assertEqual(len(commits), 1)
        self.assertEqual(commits[0]['data']['commit'], removed_commit)
        self.assertEqual(commits[0]['category'], 'commit')

        git_exec(self.working_dirpath, 'checkout', 'master')
        git_exec(self.working_dirpath, 'branch', '-D', 'mybranch')

        before = datetime_utcnow().timestamp()
        commits = self.fetch_latest_items()
        after = datetime_utcnow().timestamp()

        self.assertEqual(len(commits), 1)

        commit = commits[0]
        self.assertEqual(commit['backend_name'], 'Git')
        self.assertEqual(commit['origin'], self.working_dirpath)
        self.assertEqual(commit['uuid'], uuid(self.working_dirpath, removed_commit))
        self.assertEqual(commit['category'], 'removed_commit')
        self.assertEqual(commit['tag'], self.working_dirpath)
        self.assertIsNone(commit['offset'])
        self.assertDictEqual(commit['data'], {'commit': removed_commit})
        self.assertDictEqual(commit['search_fields'], {'item_id': removed_commit})
        self.assertGreaterEqual(commit['updated_on'], before)
        self.assertLessEqual(commit['updated_on'], after)

    def test_amended_commit(self):
        """Test whether amended commits are fetched as removed before the new ones"""

        original_commit, amended_commit = self.amend_new_commit()

        commits = self.fetch_latest_items()
        self.assertEqual(len(commits), 2)

        commit = commits[0]
        self.assertEqual(commit['data']['commit'], original_commit)
        self.assertEqual(commit['category'], 'removed_commit')

        commit = commits[1]
        self.assertEqual(commit['data']['commit'], amended_commit)
        self.assertEqual(commit['category'], 'commit')
        self.assertEqual(commit['offset'], amended_commit)

    def test_summary(self):
        """Test whether removed commits are not counted as fetched items"""

        original_commit, amended_commit = self.amend_new_commit()

        commits = self.fetch_latest_items()
        self.assertEqual(len(commits), 2)
        self.assertEqual(commits[0]['data']['commit'], original_commit)
        self.assertEqual(commits[0]['category'], 'removed_commit')
        self.assertEqual(commits[1]['data']['commit'], amended_commit)
        self.assertEqual(commits[1]['category'], 'commit')

        summary = self.git.summary
        self.assertEqual(summary.fetched, 1)
        self.assertEqual(summary.removed, 1)
        self.assertEqual(summary.total, 2)
        self.assertEqual(summary.last_uuid, uuid(self.working_dirpath, amended_commit))
        self.assertEqual(summary.last_offset, amended_commit)

    def test_removed_commits_not_repeated(self):
        """Test whether removed commits are fetched only once"""

        original_commit, amended_commit = self.amend_new_commit()

        commits = self.fetch_latest_items()
        self.assertEqual(len(commits), 2)
        self.assertEqual(commits[0]['data']['commit'], original_commit)
        self.assertEqual(commits[0]['category'], 'removed_commit')
        self.assertEqual(commits[1]['data']['commit'], amended_commit)
        self.assertEqual(commits[1]['category'], 'commit')

        commits = self.fetch_latest_items()
        self.assertListEqual(commits, [])
        self.assertEqual(self.git.summary.removed, 0)

    def test_deleted_branch(self):
        """Test whether the commits of a deleted branch are removed"""

        git_exec(self.working_dirpath, 'checkout', '-b', 'mybranch')
        first_commit = create_commit(self.working_dirpath, 'First commit')
        second_commit = create_commit(self.working_dirpath, 'Second commit')

        # New commits can come in any order
        commits = self.fetch_latest_items()
        self.assertEqual(len(commits), 2)

        hashes = [commit['data']['commit'] for commit in commits]
        self.assertCountEqual(hashes, [first_commit, second_commit])

        for commit in commits:
            self.assertEqual(commit['category'], 'commit')

        git_exec(self.working_dirpath, 'checkout', 'master')
        git_exec(self.working_dirpath, 'branch', '-D', 'mybranch')

        # Removed commits are sorted from the oldest to the newest
        commits = self.fetch_latest_items()
        self.assertEqual(len(commits), 2)
        self.assertEqual(commits[0]['data']['commit'], first_commit)
        self.assertEqual(commits[0]['category'], 'removed_commit')
        self.assertEqual(commits[1]['data']['commit'], second_commit)
        self.assertEqual(commits[1]['category'], 'removed_commit')

    def test_deleted_merged_branch(self):
        """Test whether no commits are removed when a merged branch is deleted"""

        git_exec(self.working_dirpath, 'branch', '-D', 'lzp')

        commits = self.fetch_latest_items()
        self.assertListEqual(commits, [])

    def test_rewound_branch(self):
        """Test whether commits are removed when a branch is rewound"""

        # No new objects are fetched. The merge commit and the
        # commit from 'lzp' are removed because that branch
        # is also deleted.
        git_exec(self.working_dirpath, 'branch', '-D', 'lzp')
        git_exec(self.working_dirpath, 'reset', '--hard', 'HEAD~1')

        commits = self.fetch_latest_items()
        self.assertEqual(len(commits), 2)
        self.assertEqual(commits[0]['data']['commit'], '51a3b654f252210572297f47597b31527c475fb8')
        self.assertEqual(commits[0]['category'], 'removed_commit')
        self.assertEqual(commits[1]['data']['commit'], '456a68ee1407a77f3e804a30dff245bb6c6b872f')
        self.assertEqual(commits[1]['category'], 'removed_commit')

    def test_partially_rewritten_branch(self):
        """Test whether only the rewritten commits of a branch are removed"""

        git_exec(self.working_dirpath, 'checkout', '-b', 'mybranch')
        first_commit = create_commit(self.working_dirpath, 'First commit')
        second_commit = create_commit(self.working_dirpath, 'Second commit')
        third_commit = create_commit(self.working_dirpath, 'Third commit')

        # New commits can come in any order
        commits = self.fetch_latest_items()
        self.assertEqual(len(commits), 3)

        hashes = [commit['data']['commit'] for commit in commits]
        self.assertCountEqual(hashes, [first_commit, second_commit, third_commit])

        for commit in commits:
            self.assertEqual(commit['category'], 'commit')

        # Rewrite the history after the first commit. The second
        # and the third commits are replaced by two new ones, while
        # the first commit is kept.
        git_exec(self.working_dirpath, 'reset', '--hard', first_commit)
        fourth_commit = create_commit(self.working_dirpath, 'Fourth commit')
        fifth_commit = create_commit(self.working_dirpath, 'Fifth commit')

        commits = self.fetch_latest_items()
        self.assertEqual(len(commits), 4)

        # Removed commits come first, from the oldest to the newest
        self.assertEqual(commits[0]['data']['commit'], second_commit)
        self.assertEqual(commits[0]['category'], 'removed_commit')
        self.assertEqual(commits[1]['data']['commit'], third_commit)
        self.assertEqual(commits[1]['category'], 'removed_commit')

        # New commits can come in any order
        hashes = [commit['data']['commit'] for commit in commits[2:]]
        self.assertCountEqual(hashes, [fourth_commit, fifth_commit])

        for commit in commits[2:]:
            self.assertEqual(commit['category'], 'commit')

        self.assertEqual(self.git.summary.fetched, 2)
        self.assertEqual(self.git.summary.removed, 2)

    def test_removed_commits_not_tracked(self):
        """Test whether removed commits are not fetched when they are not tracked"""

        _, amended_commit = self.amend_new_commit()

        commits = self.fetch_latest_items(track_removed=False)
        self.assertEqual(len(commits), 1)
        self.assertEqual(commits[0]['data']['commit'], amended_commit)
        self.assertEqual(commits[0]['category'], 'commit')
        self.assertEqual(self.git.summary.removed, 0)

    def test_removed_commits_not_tracked_before(self):
        """Test whether commits removed during a sync without tracking are not returned later"""

        _, amended_commit = self.amend_new_commit()

        # The original commit is removed in this sync but
        # removed commits are not tracked
        commits = self.fetch_latest_items(track_removed=False)
        self.assertEqual(len(commits), 1)
        self.assertEqual(commits[0]['data']['commit'], amended_commit)
        self.assertEqual(commits[0]['category'], 'commit')

        # Removed commits are only the ones removed in the current
        # sync, so the original commit is not returned now
        commits = self.fetch_latest_items()
        self.assertListEqual(commits, [])
        self.assertEqual(self.git.summary.fetched, 0)
        self.assertEqual(self.git.summary.removed, 0)

    def test_only_removed_commits(self):
        """Test the summary when only removed commits are fetched"""

        git_exec(self.working_dirpath, 'checkout', '-b', 'mybranch')
        first_commit = create_commit(self.working_dirpath, 'First commit')
        second_commit = create_commit(self.working_dirpath, 'Second commit')

        # New commits can come in any order
        commits = self.fetch_latest_items()
        self.assertEqual(len(commits), 2)

        hashes = [commit['data']['commit'] for commit in commits]
        self.assertCountEqual(hashes, [first_commit, second_commit])

        for commit in commits:
            self.assertEqual(commit['category'], 'commit')

        # Remove the last commit without adding new ones
        git_exec(self.working_dirpath, 'reset', '--hard', first_commit)

        commits = self.fetch_latest_items()
        self.assertEqual(len(commits), 1)
        self.assertEqual(commits[0]['data']['commit'], second_commit)
        self.assertEqual(commits[0]['category'], 'removed_commit')

        # Removed commits only update the removed counter and the total
        summary = self.git.summary
        self.assertEqual(summary.fetched, 0)
        self.assertEqual(summary.removed, 1)
        self.assertEqual(summary.total, 1)
        self.assertIsNone(summary.last_uuid)
        self.assertIsNone(summary.min_updated_on)
        self.assertIsNone(summary.max_updated_on)
        self.assertIsNone(summary.last_updated_on)
        self.assertIsNone(summary.min_offset)
        self.assertIsNone(summary.max_offset)
        self.assertIsNone(summary.last_offset)

    def test_track_removed_without_latest_items(self):
        """Test whether removed commits are ignored when latest items are not fetched"""

        _, amended_commit = self.amend_new_commit()

        with self.assertLogs('perceval.backends.core.git', level='INFO') as cm:
            commits = [commit for commit in self.git.fetch(track_removed=True)]

        self.assertEqual(len(commits), 10)
        self.assertEqual(commits[-1]['data']['commit'], amended_commit)

        for commit in commits:
            self.assertEqual(commit['category'], 'commit')

        self.assertEqual(self.git.summary.removed, 0)

        expected = ("INFO:perceval.backends.core.git:"
                    "Removed commits not tracked in '{}' git repository; "
                    "only available when fetching the latest items").format(self.working_dirpath)
        self.assertIn(expected, cm.output)

    def test_track_removed_on_recovery(self):
        """Test whether removed commits are ignored when recovering from a commit"""

        from_commit = 'c6ba8f7a1058db3e6b4bc6f1090e932b107605fb'

        with self.assertLogs('perceval.backends.core.git', level='INFO') as cm:
            commits = [commit for commit in self.git.fetch(recovery_commit=from_commit,
                                                           track_removed=True)]

        self.assertEqual(len(commits), 5)
        self.assertEqual(commits[0]['data']['commit'], from_commit)

        for commit in commits:
            self.assertEqual(commit['category'], 'commit')

        expected = ("INFO:perceval.backends.core.git:"
                    "Removed commits not tracked in '{}' git repository; "
                    "not available when recovering from a commit").format(self.working_dirpath)
        self.assertIn(expected, cm.output)

    def test_track_removed_from_log_file(self):
        """Test whether removed commits are ignored when commits are fetched from a log file"""

        log_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data/git/git_log.txt')
        git = Git('http://example.com.git', log_path)

        with self.assertLogs('perceval.backends.core.git', level='INFO') as cm:
            commits = [commit for commit in git.fetch(track_removed=True)]

        self.assertEqual(len(commits), 10)

        for commit in commits:
            self.assertEqual(commit['category'], 'commit')

        expected = ("INFO:perceval.backends.core.git:"
                    "Removed commits not tracked in 'http://example.com.git' git repository; "
                    "not available when fetching from a log file")
        self.assertIn(expected, cm.output)


class TestGitCommand(TestCaseGit):
    """GitCommand tests"""

    def setUp(self):
        super().setUp()
        self.tmp_path = tempfile.mkdtemp(prefix='perceval_')

    def tearDown(self):
        super().tearDown()
        shutil.rmtree(self.tmp_path)

    def test_backend_class(self):
        """Test if the backend class is Git"""

        self.assertIs(GitCommand.BACKEND, Git)

    @unittest.mock.patch('os.path.expanduser')
    def test_gitpath_init(self, mock_expanduser):
        """Test gitpath initialization"""

        mock_expanduser.return_value = os.path.join(self.tmp_path, 'testpath')

        args = ['http://example.com/']

        cmd = GitCommand(*args)
        self.assertEqual(cmd.parsed_args.gitpath,
                         os.path.join(self.tmp_path, 'testpath/http://example.com/-git'))

        args = ['http://example.com/',
                '--git-log', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data/git/git_log.txt')]

        cmd = GitCommand(*args)
        self.assertEqual(cmd.parsed_args.gitpath, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                               'data/git/git_log.txt'))

        args = ['http://example.com/',
                '--git-path', '/tmp/gitpath']

        cmd = GitCommand(*args)
        self.assertEqual(cmd.parsed_args.gitpath, '/tmp/gitpath')

        args = ['http://example.com/',
                '--base-path', '/tmp/basepath']

        cmd = GitCommand(*args)
        self.assertEqual(cmd.parsed_args.gitpath, '/tmp/basepath/http://example.com/-git')

        args = ['/tmp/gitpath/']

        cmd = GitCommand(*args)
        self.assertEqual(cmd.parsed_args.gitpath,
                         os.path.join(self.tmp_path, 'testpath/tmp/gitpath/-git'))

    def test_setup_cmd_parser(self):
        """Test if it parser object is correctly initialized"""

        parser = GitCommand.setup_cmd_parser()
        self.assertIsInstance(parser, BackendCommandArgumentParser)
        self.assertEqual(parser._backend, Git)

        args = ['http://example.com/',
                '--git-log', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data/git/git_log.txt'),
                '--tag', 'test',
                '--from-date', '1970-01-01',
                '--to-date', '2100-01-01',
                '--no-update']

        parsed_args = parser.parse(*args)
        self.assertEqual(parsed_args.uri, 'http://example.com/')
        self.assertEqual(parsed_args.git_log, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                           'data/git/git_log.txt'))
        self.assertEqual(parsed_args.tag, 'test')
        self.assertEqual(parsed_args.from_date, DEFAULT_DATETIME)
        self.assertEqual(parsed_args.to_date, DEFAULT_LAST_DATETIME)
        self.assertEqual(parsed_args.branches, None)
        self.assertTrue(parsed_args.no_update)
        self.assertFalse(parsed_args.track_removed)
        self.assertTrue(parsed_args.ssl_verify)

        args = ['http://example.com/',
                '--git-path', '/tmp/gitpath',
                '--branches', 'master', 'testing']

        parsed_args = parser.parse(*args)
        self.assertEqual(parsed_args.git_path, '/tmp/gitpath')
        self.assertEqual(parsed_args.uri, 'http://example.com/')
        self.assertEqual(parsed_args.branches, ['master', 'testing'])
        self.assertFalse(parsed_args.no_update)
        self.assertTrue(parsed_args.ssl_verify)

        args = ['http://example.com/',
                '--base-path', '/tmp/basepath',
                '--no-ssl-verify']

        parsed_args = parser.parse(*args)
        self.assertEqual(parsed_args.base_path, '/tmp/basepath')
        self.assertEqual(parsed_args.uri, 'http://example.com/')
        self.assertFalse(parsed_args.ssl_verify)

        args = ['http://example.com/',
                '--git-path', '/tmp/gitpath',
                '--recovery', 'foocommit']

        parsed_args = parser.parse(*args)
        self.assertEqual(parsed_args.git_path, '/tmp/gitpath')
        self.assertEqual(parsed_args.uri, 'http://example.com/')
        self.assertEqual(parsed_args.recovery_commit, 'foocommit')
        self.assertFalse(parsed_args.no_update)
        self.assertFalse(parsed_args.latest_items)
        self.assertTrue(parsed_args.ssl_verify)

        args = ['http://example.com/',
                '--git-path', '/tmp/gitpath',
                '--latest-items',
                '--track-removed']

        parsed_args = parser.parse(*args)
        self.assertEqual(parsed_args.git_path, '/tmp/gitpath')
        self.assertEqual(parsed_args.uri, 'http://example.com/')
        self.assertTrue(parsed_args.latest_items)
        self.assertTrue(parsed_args.track_removed)

    def test_mutual_exclusive_update(self):
        """Test whether an exception is thrown when no-update and latest-items flags are set"""

        parser = GitCommand.setup_cmd_parser()
        args = ['http://example.com/',
                '--git-path', '/tmp/gitpath',
                '--branches', 'master', 'testing',
                '--no-update', '--latest-items']

        with self.assertRaises(SystemExit):
            _ = parser.parse(*args)

    def test_mutual_exclusive_recovery(self):
        """Test whether an exception is thrown when recovery and latest-items flags are set"""

        parser = GitCommand.setup_cmd_parser()
        args = ['http://example.com/',
                '--git-path', '/tmp/gitpath',
                '--recovery', 'foocommit',
                '--latest-items']

        with self.assertRaises(SystemExit):
            _ = parser.parse(*args)


class TestGitParser(TestCaseGit):
    """Git parser tests"""

    def test_parser(self):
        """Test if it parsers a git log stream"""

        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data/git/git_log.txt"), 'r') as f:
            parser = GitParser(f)
            commits = [commit for commit in parser.parse()]

        self.assertEqual(len(commits), 10)

        expected = {
            'commit': '456a68ee1407a77f3e804a30dff245bb6c6b872f',
            'parents': [
                'ce8e0b86a1e9877f42fe9453ede418519115f367',
                '51a3b654f252210572297f47597b31527c475fb8'],
            'refs': ['HEAD -> refs/heads/master'],
            'Merge': 'ce8e0b8 51a3b65',
            'Author': 'Zhongpeng Lin (林中鹏) <lin.zhp@example.com>',
            'AuthorDate': 'Tue Feb 11 22:10:39 2014 -0800',
            'Commit': 'Zhongpeng Lin (林中鹏) <lin.zhp@example.com>',
            'CommitDate': 'Tue Feb 11 22:10:39 2014 -0800',
            'message': "Merge branch 'lzp'\n\nConflicts:\n\taaa/otherthing",
            'files': [
                {
                    'file': "aaa/otherthing.renamed",
                    'added': '1',
                    'removed': '0',
                    'modes': ['100644', '100644', '100644'],
                    'indexes': ['e69de29...', '58a6c75...', '58a6c75...'],
                    'action': 'MR'
                }
            ]
        }
        self.assertDictEqual(commits[0], expected)

        expected = {
            'commit': 'c0d66f92a95e31c77be08dc9d0f11a16715d1885',
            'parents': ['7debcf8a2f57f86663809c58b5c07a398be7674c'],
            'refs': [],
            'Author': 'Eduardo Morais <companheiro.vermelho@example.com>',
            'AuthorDate': 'Tue Aug 14 14:35:02 2012 -0300',
            'Commit': 'Eduardo Morais <companheiro.vermelho@example.com>',
            'CommitDate': 'Tue Aug 14 14:35:02 2012 -0300',
            'message': 'Deleted and renamed file',
            'files': [
                {
                    'file': 'bbb/bthing',
                    'added': '0',
                    'removed': '0',
                    'modes': ['100644', '000000'],
                    'indexes': ['e69de29...', '0000000...'],
                    'action': 'D'
                },
                {
                    'file': 'bbb/something',
                    'newfile': 'bbb/something.renamed',
                    'added': '0',
                    'removed': '0',
                    'modes': ['100644', '100644'],
                    'indexes': ['e69de29...', 'e69de29...'],
                    'action': 'R100'
                }
            ]
        }
        self.assertDictEqual(commits[5], expected)

        expected = {
            'commit': '49345fe87bd1dfad7e682f6554f7472c5576a8c7',
            'parents': [],
            'refs': [],
            'Author': 'Eduardo Morais <companheiro.vermelho@example.com>',
            'AuthorDate': 'Tue Jan 9 15:30:49 2018 +0100',
            'Commit': 'Eduardo Morais <companheiro.vermelho@example.com>',
            'CommitDate': 'Tue Jan 9 15:30:49 2018 +0100',
            'message': 'Moving things around',
            'files': [
                {
                    'file': 'src1/file3.txt',
                    'newfile': 'src3/file3.txt',
                    'added': '0',
                    'removed': '0',
                    'modes': ['100644', '100644'],
                    'indexes': ['802992c...', '802992c...'],
                    'action': 'R100'
                },
                {
                    'file': 'src2/file2.txt',
                    'newfile': 'src3/file4.txt',
                    'added': '0',
                    'removed': '0',
                    'modes': ['100644', '100644'],
                    'indexes': ['802992c...', '802992c...'],
                    'action': 'R100'
                }
            ]
        }

        self.assertDictEqual(commits[9], expected)

    def test_parser_renamed_files(self):
        """Check it moved or copied files are correctly renamed"""

        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data/git/git_log_moved.txt"), 'r') as f:
            parser = GitParser(f)
            commits = [commit for commit in parser.parse()]

        self.assertEqual(len(commits), 1)

        expected = {
            'commit': '1e6250992e6cddebfaf4e6fdf241171091874523',
            'parents': ['ff93e98029e7b8356bf87456df0254332f4a6549'],
            'refs': [],
            'Author': 'John Smith <jsmith@example.com>',
            'AuthorDate': 'Tue Nov 22 14:00:06 2016 +0100',
            'Commit': 'John Smith <jsmith@example.com>',
            'CommitDate': 'Tue Nov 22 14:00:06 2016 +0100',
            'message': '[backends] Move backends to core sub-package',
            'files': [
                {
                    'file': 'perceval/backends/core/__init__.py',
                    'added': '0',
                    'removed': '0',
                    'modes': ['000000', '100644'],
                    'indexes': ['0000000', 'e69de29'],
                    'action': 'A'
                },
                {
                    'file': 'perceval/backends/bugzilla.py',
                    'newfile': 'perceval/backends/core/bugzilla.py',
                    'added': '4',
                    'removed': '4',
                    'modes': ['100644', '100644'],
                    'indexes': ['232acb3', '7923641'],
                    'action': 'R098'
                }
            ]
        }

        self.assertDictEqual(commits[0], expected)

    def test_parser_quoted_paths(self):
        """Check whether paths quoted by Git are decoded"""

        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "data/git/git_log_quoted_paths.txt"), 'r') as f:
            parser = GitParser(f)
            commits = [commit for commit in parser.parse()]

        self.assertEqual(len(commits), 2)

        expected_files = [
            {
                'file': 'café.txt',
                'added': '1',
                'removed': '0',
                'modes': ['000000', '100644'],
                'indexes': ['0000000', '587be6b'],
                'action': 'A'
            },
            {
                'file': 'olddir/documentación.txt',
                'added': '1',
                'removed': '0',
                'modes': ['000000', '100644'],
                'indexes': ['0000000', 'bca70f3'],
                'action': 'A'
            }
        ]

        self.assertListEqual(commits[0]['files'], expected_files)

        # Git quotes each side of a rename on its own, so both are decoded
        # and the stats are still matched to the right file
        expected_renamed_files = [
            {
                'file': 'café.txt',
                'newfile': 'café-renamed.txt',
                'added': '0',
                'removed': '0',
                'modes': ['100644', '100644'],
                'indexes': ['587be6b', '587be6b'],
                'action': 'R100'
            },
            {
                'file': 'olddir/documentación.txt',
                'newfile': 'newdir/documentación.txt',
                'added': '0',
                'removed': '0',
                'modes': ['100644', '100644'],
                'indexes': ['bca70f3', 'bca70f3'],
                'action': 'R100'
            }
        ]

        self.assertListEqual(commits[1]['files'], expected_renamed_files)

    def test_parser_renamed_files_with_braces(self):
        """Check if renamed files with braces are correctly parsed"""

        log_file = "data/git/git_log_moved_special_files.txt"

        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), log_file), 'r') as f:
            parser = GitParser(f)
            commits = [commit for commit in parser.parse()]

        expected = {
            "commit": "7441fd43783dcf2fbc7850fb9c40612f45c67219",
            "parents": ["5b21b0e881531ab3ba7fe4af8020970c5df40baa"],
            "refs": ["HEAD -> refs/heads/master"],
            "Author": "John Smith <jsmith@example.com>",
            "AuthorDate": "Fri Mar 28 12:24:17 2025 +0100",
            "Commit": "John Smith <jsmith@example.com>",
            "CommitDate": "Fri Mar 28 12:24:17 2025 +0100",
            "message": "Move files between dirs",
            "files": [
                {
                    'file': 'audio/assets/Test => TS.ipynb',
                    'added': '12',
                    'removed': '85',
                    'modes': ['100644', '100644'],
                    'indexes': ['8de566a', 'b40f49e'],
                    'action': 'M'

                },
                {
                    'file': 'audio/assets/Test => A.ipynb',
                    'newfile': 'audio/assets/TestA.ipynb',
                    'added': '0',
                    'removed': '0',
                    'modes': ['100644', '100644'],
                    'indexes': ['8de566a', '8de566a'],
                    'action': 'R100'
                },
                {
                    "modes": ["100644", "100644"],
                    "indexes": ["e69de29", "e69de29"],
                    "action": "R100",
                    "file": "dir2}/file5}",
                    "newfile": "dir2}/dir_in1/dir_in2/file5}",
                    "added": "0",
                    "removed": "0"
                },
                {
                    "modes": ["100644", "100644"],
                    "indexes": ["e69de29", "e69de29"],
                    "action": "R100",
                    "file": "dir{1/f{file}4",
                    "newfile": "dir2}/f{file}4",
                    "added": "0",
                    "removed": "0"
                },
                {
                    "modes": ["100644", "100644"],
                    "indexes": ["e69de29", "e69de29"],
                    "action": "R100",
                    "file": "dir{1/f{file}3",
                    "newfile": "dir{1/{{directory_1}}/f{file}3",
                    "added": "0",
                    "removed": "0"
                },
                {
                    "modes": ["100644", "100644"],
                    "indexes": ["e69de29", "e69de29"],
                    "action": "R087",
                    "file": "examples/sentiment/data.py",
                    "newfile": "examples/text/data.py",
                    "added": "21",
                    "removed": "18"
                },
                {
                    "modes": ["100644", "100644"],
                    "indexes": ["e69de29", "e69de29"],
                    "action": "R100",
                    "file": "dir2}/file6{",
                    "newfile": "file6{",
                    "added": "0",
                    "removed": "0"
                },
                {
                    'file': 'Actions/pipeline-template/{{outputDir}}/.github/workflows/pipeline.yaml',
                    'newfile': 'tests/testfile_github/expected_iam.yaml',
                    'added': '45',
                    'removed': '69',
                    'modes': ['100644', '100644'],
                    'indexes': ['1d90095', 'e195cca'],
                    'action': 'C058'

                },
                {
                    'file': 'Actions/pipeline-template/{{outputDir}}/.github/workflows/pipeline.yaml',
                    'newfile': 'tests/testfile_github/expected_oidc.yaml',
                    'added': '35',
                    'removed': '70',
                    'modes': ['100644', '100644'],
                    'indexes': ['1d90095', '7e4451d'],
                    'action': 'C058'

                },
                {
                    "modes": ["100644", "100644"],
                    "indexes": ["e69de29", "e69de29"],
                    "action": "R100",
                    "file": "{{file1}}",
                    "newfile": "{{file3}}",
                    "added": "0",
                    "removed": "0"
                },
            ]
        }

        self.assertEqual(len(commits), 1)

        self.assertEqual(commits[0], expected)

    def test_parser_merge_renamed_files(self):
        """Check if renamed files in merges are correctly parsed"""

        log_file = "data/git/git_log_merge_moved.txt"

        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), log_file), 'r') as f:
            parser = GitParser(f)
            commits = [commit for commit in parser.parse()]

        expected_0 = {
            'Author': 'John Smith <jsmith@example.com>',
            'AuthorDate': 'Thu Apr 4 13:15:54 2024 -0700',
            'Commit': 'GitHub <noreply@github.com>',
            'CommitDate': 'Thu Apr 4 13:15:54 2024 -0700',
            'Merge': 'e8e76c3e4 61230f999',
            'commit': 'f864da5d2731399f37de63f3b9c2e1601cb88f2a',
            'files': [
                {
                    'added': '9',
                    'file': 'Software/{tests/Software.Tests/Query/Pipeline => src/Pagination}/TracingAsyncEnumerator.cs',
                    'removed': '6'
                },
                {
                    'added': '6',
                    'file': 'Software/src/Resource/FullFidelity/{ChangeFeedItemChange{T}.cs => ChangeFeedItem.cs}',
                    'removed': '6'
                },
                {
                    'action': 'MM',
                    'added': '3',
                    'file': 'Software/tests/Software.EmulatorTests/Software.EmulatorTests.csproj',
                    'indexes': ['edcc4aae1', '509e89c0a', '014ed26c2'],
                    'modes': ['100644', '100644', '100644'],
                    'removed': '0'
                }
            ],
            'message': "Merge branch 'master' into users/asd/pwd",
            'parents': ['e8e76c3e45c039efec5b9f587ff75761445a19c8', '61230f9999326ed7bc93884ecd31fcc135bcb974'],
            'refs': []
        }

        expected_1 = {
            'Author': 'John Smith <jsmith@example.com>',
            'AuthorDate': 'Tue Feb 11 22:10:39 2014 -0800',
            'Commit': 'John Smith <jsmith@example.com>',
            'CommitDate': 'Tue Feb 11 22:10:39 2014 -0800',
            'Merge': 'ce8e0b8 51a3b65',
            'commit': '456a68ee1407a77f3e804a30dff245bb6c6b872f',
            'files': [
                {
                    'action': 'MR',
                    'added': '1',
                    'file': 'aaa/sample => file.py',
                    'indexes': ['e69de29...', '58a6c75...', '58a6c75...'],
                    'modes': ['100644', '100644', '100644'],
                    'removed': '0'
                }
            ],
            'message': "Merge branch 'lzp'",
            'parents': ['ce8e0b86a1e9877f42fe9453ede418519115f367', '51a3b654f252210572297f47597b31527c475fb8'],
            'refs': ['HEAD -> refs/heads/master']
        }

        self.assertEqual(len(commits), 2)

        self.assertEqual(commits[0], expected_0)
        self.assertEqual(commits[1], expected_1)

    def test_parser_merge_commit(self):
        """Test if it parses all the available data on a merge commit"""

        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data/git/git_log_merge.txt"), 'r') as f:
            parser = GitParser(f)
            commits = [commit for commit in parser.parse()]

        self.assertEqual(len(commits), 2)

        expected = {
            'commit': '8cbdd85bda499d028b8f128191f392d701e8e41d',
            'parents': [
                '72b5ac54d620b29cae23d25f0405f2765b466f72',
                '302f0493f0bfaabd6f77ce7bfaa12620abf74948'
            ],
            'refs': [],
            'Merge': '72b5ac5 302f049',
            'Author': 'Linus Torvalds <torvalds@linux-foundation.org>',
            'AuthorDate': 'Tue Aug 2 19:47:06 2016 -0400',
            'Commit': 'Linus Torvalds <torvalds@linux-foundation.org>',
            'CommitDate': 'Tue Aug 2 19:47:06 2016 -0400',
            'message': "Merge tag 'for-linus-v4.8' of git://github.com/martinbrandenburg/linux",
            'files': [
                {
                    'file': "Documentation/filesystems/orangefs.txt",
                    'added': '46',
                    'removed': '4'
                },
                {
                    'file': "fs/orangefs/dcache.c",
                    'added': '4',
                    'removed': '0'
                },
                {
                    'file': "fs/orangefs/inode.c",
                    'added': '3',
                    'removed': '3'
                }
            ]
        }
        self.assertDictEqual(commits[0], expected)

        expected = {
            'commit': '456a68ee1407a77f3e804a30dff245bb6c6b872f',
            'parents': [
                'ce8e0b86a1e9877f42fe9453ede418519115f367',
                '51a3b654f252210572297f47597b31527c475fb8'
            ],
            'refs': ['HEAD -> refs/heads/master'],
            'Merge': 'ce8e0b8 51a3b65',
            'Author': 'Zhongpeng Lin (林中鹏) <lin.zhp@example.com>',
            'AuthorDate': 'Tue Feb 11 22:10:39 2014 -0800',
            'Commit': 'Zhongpeng Lin (林中鹏) <lin.zhp@example.com>',
            'CommitDate': 'Tue Feb 11 22:10:39 2014 -0800',
            'message': "Merge branch 'lzp'\n\nConflicts:\n\taaa/otherthing",
            'files': [
                {
                    'file': "aaa/otherthing.renamed",
                    'added': '1',
                    'removed': '0',
                    'modes': ['100644', '100644', '100644'],
                    'indexes': ['e69de29...', '58a6c75...', '58a6c75...'],
                    'action': 'MR'
                }
            ]
        }
        self.assertDictEqual(commits[1], expected)

    def test_parser_trailers_commit(self):
        """Test if it parses all the available data of commits with trailers"""

        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data/git/git_log_trailers.txt"), 'r') as f:
            parser = GitParser(f)
            commits = [commit for commit in parser.parse()]

        self.assertEqual(len(commits), 3)

        expected = {
            'commit': '7debcf8a2f57f86663809c58b5c07a398be7674c',
            'parents': ['87783129c3f00d2c81a3a8e585eb86a47e39891a'],
            'refs': [],
            'Author': 'Eduardo Morais <companheiro.vermelho@example.com>',
            'AuthorDate': 'Tue Aug 14 14:33:27 2012 -0300',
            'Commit': 'Eduardo Morais <companheiro.vermelho@example.com>',
            'CommitDate': 'Tue Aug 14 14:33:27 2012 -0300',
            'Signed-off-by': [
                'John Smith <jsmith@example.com>',
                'John Doe <jdoe@example.com>'
            ],
            'Reported-by': [
                'Jane Doe <jane@example.com>'
            ],
            'message': "Commit with a list of trailers\n"
                       "\n"
                       "Signed-off-by: John Smith <jsmith@example.com>\n"
                       "MyTrailer: this is my trailer\n"
                       "Signed-off-by: John Doe <jdoe@example.com>\n"
                       "Reported-by: Jane Doe <jane@example.com>",
            'files': [
                {
                    'file': 'bbb/ccc/yet_anotherthing',
                    'added': '0',
                    'removed': '0',
                    'modes': ['000000', '100644'],
                    'indexes': ['0000000...', 'e69de29...'],
                    'action': 'A'
                }
            ]
        }

        self.assertDictEqual(commits[0], expected)

    def test_parser_empty_log(self):
        """Test if it parsers an empty git log stream"""

        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data/git/git_log_empty.txt"), 'r') as f:
            parser = GitParser(f)
            commits = [commit for commit in parser.parse()]

        self.assertListEqual(commits, [])

    def test_commit_pattern(self):
        """Test commit pattern"""

        pattern = GitParser.GIT_COMMIT_REGEXP

        s = "commit bc57a9209f096a130dcc5ba7089a8663f758a703"
        m = pattern.match(s)
        self.assertEqual(m.group('commit'), "bc57a9209f096a130dcc5ba7089a8663f758a703")

        s = "commit ce8e0b86a1e9877f42fe9453ede418519115f367 589bb080f059834829a2a5955bebfd7c2baa110a"
        m = pattern.match(s)
        self.assertEqual(m.group('commit'), "ce8e0b86a1e9877f42fe9453ede418519115f367")
        self.assertEqual(m.group('parents'), "589bb080f059834829a2a5955bebfd7c2baa110a")

        s = "commit 51a3b654f252210572297f47597b31527c475fb8 589bb080f059834829a2a5955bebfd7c2baa110a (refs/heads/lzp)"
        m = pattern.match(s)
        self.assertEqual(m.group('commit'), "51a3b654f252210572297f47597b31527c475fb8")
        self.assertEqual(m.group('parents'), "589bb080f059834829a2a5955bebfd7c2baa110a")
        self.assertEqual(m.group('refs'), "refs/heads/lzp")

        s = "commit 456a68ee1407a77f3e804a30dff245bb6c6b872f ce8e0b86a1e9877f42fe9453ede418519115f367" + \
            " 51a3b654f252210572297f47597b31527c475fb8 (HEAD -> refs/heads/master)"
        m = pattern.match(s)
        self.assertEqual(m.group('commit'), "456a68ee1407a77f3e804a30dff245bb6c6b872f")
        self.assertEqual(m.group('parents'), "ce8e0b86a1e9877f42fe9453ede418519115f367 51a3b654f252210572297f47597b31527c475fb8")
        self.assertEqual(m.group('refs'), "HEAD -> refs/heads/master")

    def test_header_trailer_pattern(self):
        """Test header pattern"""

        pattern = GitParser.GIT_HEADER_TRAILER_REGEXP

        s = "Merge: ce8e0b8 51a3b65"
        m = pattern.match(s)
        self.assertEqual(m.group('name'), "Merge")
        self.assertEqual(m.group('value'), "ce8e0b8 51a3b65")

        s = "Author:     Eduardo Morais <companheiro.vermelho@example.com>"
        m = pattern.match(s)
        self.assertEqual(m.group('name'), "Author")
        self.assertEqual(m.group('value'), "Eduardo Morais <companheiro.vermelho@example.com>")

        s = "CommitDate: Tue Feb 11 22:07:49 2014 -0800"
        m = pattern.match(s)
        self.assertEqual(m.group('name'), "CommitDate")
        self.assertEqual(m.group('value'), "Tue Feb 11 22:07:49 2014 -0800")

        s = "Signed-off-by:    Jonh Doe <jdoe@example.com>"
        m = pattern.match(s)
        self.assertEqual(m.group('name'), "Signed-off-by")
        self.assertEqual(m.group('value'), "Jonh Doe <jdoe@example.com>")

    def test_message_line_pattern(self):
        """Test message line pattern"""

        pattern = GitParser.GIT_MESSAGE_REGEXP

        s = "    \trename aaa/otherthing"
        m = pattern.match(s)
        self.assertEqual(m.group('msg'), "\trename aaa/otherthing")

        s = "    "
        m = pattern.match(s)
        self.assertEqual(m.group('msg'), "")

    def test_action_pattern(self):
        """Test action pattern"""

        pattern = GitParser.GIT_ACTION_REGEXP

        s = ":100644 000000 e69de29... 0000000... D\tbbb/bthing"
        m = pattern.match(s)
        self.assertEqual(m.group('modes'), "100644 000000 ")
        self.assertEqual(m.group('indexes'), "e69de29... 0000000... ")
        self.assertEqual(m.group('action'), "D")
        self.assertEqual(m.group('file'), "bbb/bthing")

        s = ":100644 100644 e69de29... e69de29... R100\taaa/otherthing\taaa/otherthing.renamed"
        m = pattern.match(s)
        self.assertEqual(m.group('modes'), "100644 100644 ")
        self.assertEqual(m.group('indexes'), "e69de29... e69de29... ")
        self.assertEqual(m.group('action'), "R100")
        self.assertEqual(m.group('file'), "aaa/otherthing")
        self.assertEqual(m.group('newfile'), "aaa/otherthing.renamed")

    def test_stats_pattern(self):
        """Test stats pattern"""

        pattern = GitParser.GIT_STATS_REGEXP

        s = "8\t7\tperceval/backends/gerrit.py"
        m = pattern.match(s)
        self.assertEqual(m.group('added'), "8")
        self.assertEqual(m.group('removed'), "7")
        self.assertEqual(m.group('file'), "perceval/backends/gerrit.py")

        s = "0\t0\t{aaa => bbb}/something"
        m = pattern.match(s)
        self.assertEqual(m.group('added'), "0")
        self.assertEqual(m.group('removed'), "0")
        self.assertEqual(m.group('file'), "{aaa => bbb}/something")

        s = "1\t0\tbbb/{something => something.renamed}"
        m = pattern.match(s)
        self.assertEqual(m.group('added'), "1")
        self.assertEqual(m.group('removed'), "0")
        self.assertEqual(m.group('file'), "bbb/{something => something.renamed}")

        # Test with files that have whitespaces
        s = "5\t0\t afile.txt"
        m = pattern.match(s)
        self.assertEqual(m.group('added'), "5")
        self.assertEqual(m.group('removed'), "0")
        self.assertEqual(m.group('file'), " afile.txt")

        s = "5\t0\ta fi le.txt"
        m = pattern.match(s)
        self.assertEqual(m.group('added'), "5")
        self.assertEqual(m.group('removed'), "0")
        self.assertEqual(m.group('file'), "a fi le.txt")

    def test_empty_line(self):
        """Test empty line pattern"""

        pattern = GitParser.GIT_NEXT_STATE_REGEXP

        s = ""
        m = pattern.match(s)
        self.assertIsNotNone(m)


class TestEmptyRepositoryError(TestCaseGit):
    """EmptyRepositoryError tests"""

    def test_message(self):
        """Make sure that prints the correct error"""

        e = EmptyRepositoryError(repository='gittest')
        self.assertEqual('gittest is empty', str(e))


def count_commits(gitpath):
    """Get the number of commits counting the entries on the log"""

    gitlog = git_exec(gitpath, 'log', '--oneline', '--all')
    commits = gitlog.split('\n')
    return len(commits)


def discover_refs(gitpath):
    """Get the references of local repository"""

    outs = git_exec(gitpath, 'show-ref')

    refs = {}

    for line in outs.split('\n'):
        data = line.split(' ')
        refs[data[1]] = data[0]
    return refs


class TestGitRepository(TestCaseGit):
    """GitRepository tests"""

    @classmethod
    def setUpClass(cls):
        cls.tmp_path = tempfile.mkdtemp(prefix='perceval_')
        cls.tmp_repo_path = os.path.join(cls.tmp_path, 'repos')
        os.mkdir(cls.tmp_repo_path)

        cls.git_path = os.path.join(cls.tmp_path, 'gittest')
        cls.git_detached_path = os.path.join(cls.tmp_path, 'gitdetached')
        cls.git_empty_path = os.path.join(cls.tmp_path, 'gittestempty')
        cls.git_no_refs_path = os.path.join(cls.tmp_path, 'gitnorefs')
        cls.git_alternates_path = os.path.join(cls.tmp_path, 'gitalternates')

        data_path = os.path.dirname(os.path.abspath(__file__))
        data_path = os.path.join(data_path, 'data/git')

        repos = [
            ('gittest', cls.git_path),
            ('gitdetached', cls.git_detached_path),
            ('gittestempty', cls.git_empty_path),
            ('gittest_no_refs', cls.git_no_refs_path),
            ('gitalternates', cls.git_alternates_path)
        ]

        for repo_name, repo_path in repos:
            tar_path = os.path.join(data_path, repo_name + '.tar.gz')
            subprocess.check_call(['tar', '-xzf', tar_path, '-C', cls.tmp_repo_path])

            origin_path = os.path.join(cls.tmp_repo_path, repo_name)
            git_exec(cls.tmp_path, 'clone', '-q', '--bare', origin_path, repo_path)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp_path)

    def test_init(self):
        """Test initialization"""

        repo = GitRepository('http://example.git', self.git_path)

        self.assertIsInstance(repo, GitRepository)
        self.assertEqual(repo.uri, 'http://example.git')
        self.assertEqual(repo.dirpath, self.git_path)

        # Check command environment variables
        expected = {
            'LANG': 'C',
            'PAGER': '',
            'HTTP_PROXY': '',
            'HTTPS_PROXY': '',
            'NO_PROXY': '',
            'HOME': ''
        }
        self.assertDictEqual(repo.gitenv, expected)

    def test_not_existing_repo_on_init(self):
        """Test if init fails when the repos does not exists"""

        expected = "directory '%s' is not a Git mirror of repository '%s'" \
            % (self.tmp_path, 'http://example.org')

        with self.assertRaisesRegex(RepositoryError, expected):
            _ = GitRepository('http://example.org', self.tmp_path)

    def test_clone(self):
        """Test if a git repository is cloned"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        repo = GitRepository.clone(self.git_path, new_path)

        self.assertIsInstance(repo, GitRepository)
        self.assertEqual(repo.uri, self.git_path)
        self.assertEqual(repo.dirpath, new_path)
        self.assertTrue(os.path.exists(new_path))
        self.assertTrue(os.path.exists(os.path.join(new_path, 'HEAD')))

        shutil.rmtree(new_path)

        # Disabling SSL verification must have the same behavior
        repo = GitRepository.clone(self.git_path, new_path, ssl_verify=False)

        self.assertIsInstance(repo, GitRepository)
        self.assertEqual(repo.uri, self.git_path)
        self.assertEqual(repo.dirpath, new_path)
        self.assertTrue(os.path.exists(new_path))
        self.assertTrue(os.path.exists(os.path.join(new_path, 'HEAD')))

        shutil.rmtree(new_path)

    def test_not_git(self):
        """Test if a supposed git repo is not a git repo"""

        new_path = os.path.join(self.tmp_path, 'falsegit')

        expected = "directory '%s' for Git repository '%s' does not exist" \
            % (new_path, '')

        with self.assertRaisesRegex(RepositoryError, expected):
            _ = GitRepository(uri="", dirpath=new_path)

        if not os.path.isdir(new_path):
            os.makedirs(new_path)

        expected = "directory '%s' is not a Git mirror of repository '%s'" \
            % (new_path, '')

        with self.assertRaisesRegex(RepositoryError, expected):
            _ = GitRepository(uri="", dirpath=new_path)

        shutil.rmtree(new_path)

    def test_clone_error(self):
        """Test if it raises an exception when an error occurs cloning a repository"""

        # Clone a non-git repository
        new_path = os.path.join(self.tmp_path, 'newgit')

        expected = "git command - fatal: repository '%s' does not exist" \
            % self.tmp_path

        with self.assertRaisesRegex(RepositoryError, expected):
            _ = GitRepository.clone(self.tmp_path, new_path)

    def test_clone_existing_directory(self):
        """Test if it raises an exception when tries to clone an existing directory"""

        expected = "git command - fatal: destination path '%s' already exists" \
            % (self.tmp_path)

        with self.assertRaisesRegex(RepositoryError, expected):
            _ = GitRepository.clone(self.git_path, self.tmp_path)

    def test_count_objects(self):
        """Test if it gets the number of objects in a repository"""

        new_path = os.path.join(self.tmp_path, 'newgit')
        repo = GitRepository.clone(self.git_path, new_path)

        nobjs = repo.count_objects()
        self.assertEqual(nobjs, 42)

        shutil.rmtree(new_path)

    def test_count_objects_invalid_output(self):
        """Test if an exception is raised when count_objects output is invalid"""

        new_path = os.path.join(self.tmp_path, 'newgit')
        repo = GitRepository.clone(self.git_path, new_path)

        # Check missing value
        expected = "unable to parse 'count-objects' output;" + \
            " reason: 'in-pack' entry not found"

        with unittest.mock.patch('perceval.backends.core.git.GitRepository._exec') as mock_exec:
            mock_exec.return_value = b'count: 69\n:sze: 900\n'

            with self.assertRaises(RepositoryError) as e:
                _ = repo.count_objects()

        self.assertEqual(str(e.exception), expected)

        # Check invalid output
        with unittest.mock.patch('perceval.backends.core.git.GitRepository._exec') as mock_exec:
            mock_exec.return_value = b'invalid value'

            with self.assertRaises(RepositoryError) as e:
                _ = repo.count_objects()

        shutil.rmtree(new_path)

    def test_is_detached(self):
        """Test if a repository is in detached state or not"""

        new_path = os.path.join(self.tmp_path, 'newgit')
        repo = GitRepository.clone(self.git_path, new_path)

        is_detached = repo.is_detached()
        self.assertEqual(is_detached, False)

        shutil.rmtree(new_path)

        new_path = os.path.join(self.tmp_path, 'newgit')
        repo = GitRepository.clone(self.git_detached_path, new_path)

        is_detached = repo.is_detached()
        self.assertEqual(is_detached, True)

        shutil.rmtree(new_path)

    def test_is_empty(self):
        """Test if a repository is empty or not"""

        new_path = os.path.join(self.tmp_path, 'newgit')
        repo = GitRepository.clone(self.git_path, new_path)

        is_empty = repo.is_empty()
        self.assertEqual(is_empty, False)

        shutil.rmtree(new_path)

        new_path = os.path.join(self.tmp_path, 'newgit')
        repo = GitRepository.clone(self.git_empty_path, new_path)

        is_empty = repo.is_empty()
        self.assertEqual(is_empty, True)

        shutil.rmtree(new_path)

    def test_has_alternates(self):
        """Test if a repository has alternates objects or not"""

        new_path = os.path.join(self.tmp_path, 'newgit')
        repo = GitRepository.clone(self.git_path, new_path)

        alternates = repo.has_alternates()
        self.assertEqual(alternates, False)

        shutil.rmtree(new_path)

        new_path = os.path.join(self.tmp_path, 'alternatesgit')
        repo = GitRepository.clone(self.git_alternates_path, new_path)

        alternates = repo.has_alternates()
        self.assertEqual(alternates, True)

        shutil.rmtree(new_path)

    def test_update(self):
        """Test if the repository is updated to 'origin' status"""

        new_path = os.path.join(self.tmp_path, 'newgit')
        repo = GitRepository.clone(self.git_path, new_path)

        # Check the reference of 'refs/heads/master'
        refs = discover_refs(new_path)
        self.assertEqual(refs['refs/heads/master'],
                         '456a68ee1407a77f3e804a30dff245bb6c6b872f')

        git_exec(new_path, 'update-ref',
                 'refs/heads/master',
                 '589bb080f059834829a2a5955bebfd7c2baa110a')

        # Check the new reference of 'refs/heads/master'
        refs = discover_refs(new_path)
        self.assertEqual(refs['refs/heads/master'],
                         '589bb080f059834829a2a5955bebfd7c2baa110a')

        # Update the repository to its original status
        repo.update()

        # The reference should be updated to its original value
        refs = discover_refs(new_path)
        self.assertEqual(refs['refs/heads/master'],
                         '456a68ee1407a77f3e804a30dff245bb6c6b872f')

        shutil.rmtree(new_path)

    def test_update_empty_repository(self):
        """Test if no exception is raised when the repository is empty"""

        new_path = os.path.join(self.tmp_path, 'newgit')
        repo = GitRepository.clone(self.git_empty_path, new_path)
        repo.update()

        shutil.rmtree(new_path)

    def test_sync(self):
        """Test if the repository is synchonized with its remote repo"""

        origin_path = os.path.join(self.tmp_repo_path, 'gittest')
        working_dirpath = os.path.join(self.tmp_path, 'editgit')
        new_path = os.path.join(self.tmp_path, 'newgit')
        new_file = os.path.join(working_dirpath, 'newfile')

        shutil.copytree(origin_path, working_dirpath)

        repo = GitRepository.clone(working_dirpath, new_path)
        repo.sync()

        # Count the number of commits before adding some new
        ncommits = count_commits(new_path)
        self.assertEqual(ncommits, 9)

        git_exec(working_dirpath, 'checkout', '-b', 'mybranch')

        # Create a new file and commit it to the repository
        with open(new_file, 'w') as f:
            f.write("Testing sync method")

        git_exec(working_dirpath, 'add', new_file)
        git_exec(working_dirpath, 'commit', '-m', 'Testing sync')
        git_exec(working_dirpath, 'rm', new_file)
        git_exec(working_dirpath, 'commit', '-m', 'Removing testing file for sync')

        # Count the number of commits and refs after adding
        # the branch and the file
        new_commits = repo.sync()
        ncommits = count_commits(new_path)
        self.assertEqual(ncommits, 11)
        self.assertEqual(len(new_commits), 2)

        expected = [
            'refs/heads/lzp',
            'refs/heads/master',
            'refs/heads/mybranch'
        ]
        refs = [ref for ref in discover_refs(new_path).keys()]
        refs.sort()
        self.assertListEqual(refs, expected)

        # Remove 'lzp' branch and check the number of commits and refs
        git_exec(working_dirpath, 'branch', '-D', 'lzp')

        new_commits = repo.sync()
        ncommits = count_commits(new_path)
        self.assertEqual(ncommits, 11)
        self.assertEqual(len(new_commits), 0)

        expected = [
            'refs/heads/master',
            'refs/heads/mybranch'
        ]
        refs = [ref for ref in discover_refs(new_path).keys()]
        refs.sort()
        self.assertListEqual(refs, expected)

        # Cleanup
        shutil.rmtree(working_dirpath)
        shutil.rmtree(new_path)

    def test_tag_removal_sync(self):
        """Test sync process for tag removal"""
        origin_path = os.path.join(self.tmp_repo_path, 'gittest')
        working_dirpath = os.path.join(self.tmp_path, 'editgit')
        new_path = os.path.join(self.tmp_path, 'newgit')

        shutil.copytree(origin_path, working_dirpath)

        repo = GitRepository.clone(working_dirpath, new_path)
        repo.sync()

        # Add a tag 'v.0.0-lw' to the refs and check that it exists
        git_exec(working_dirpath, 'tag', 'v.0.0-lw')

        new_commits = repo.sync()
        self.assertEqual(len(new_commits), 0)

        # Verify that the new tag 'v.0.0-lw' exists in the refs
        refs = discover_refs(new_path)
        self.assertIn('refs/tags/v.0.0-lw', refs)

        # Delete the tag 'v.0.0-lw' and check that it has been deleted from refs
        git_exec(working_dirpath, 'tag', '-d', 'v.0.0-lw')

        new_commits = repo.sync()
        self.assertEqual(len(new_commits), 0)

        # Verify that the tag 'v.0.0-lw' is no longer in the refs
        refs = discover_refs(new_path)
        self.assertNotIn('refs/tags/v.0.0-lw', refs)
        self.assertIn('refs/heads/master', refs)

        # Cleanup
        shutil.rmtree(working_dirpath)
        shutil.rmtree(new_path)

    def test_sync_track_removed_from_repos_without_refs(self):
        """Test if no removed commits are found on repositories with no refs"""

        new_path = os.path.join(self.tmp_path, 'norefs')

        repo = GitRepository.clone(self.git_no_refs_path, new_path)
        new_commits, removed_commits = repo.sync(track_removed=True)
        self.assertListEqual(new_commits, [])
        self.assertListEqual(removed_commits, [])

        shutil.rmtree(new_path)

    def test_sync_from_empty_repos(self):
        """Test sync process on empty repositories"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        repo = GitRepository.clone(self.git_empty_path, new_path)

        with self.assertRaises(EmptyRepositoryError):
            repo.sync()

        shutil.rmtree(new_path)

    def test_sync_from_repos_without_refs(self):
        """Test sync process on repositories with no refs"""

        new_path = os.path.join(self.tmp_path, 'norefs')

        repo = GitRepository.clone(self.git_no_refs_path, new_path)
        new_commits = repo.sync()
        self.assertListEqual(new_commits, [])

        shutil.rmtree(new_path)

    def test_rev_list(self):
        """Test rev-list command"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        repo = GitRepository.clone(self.git_path, new_path)
        gitrev = repo.rev_list()
        gitrev = [line for line in gitrev]

        expected = ['456a68ee1407a77f3e804a30dff245bb6c6b872f',
                    '51a3b654f252210572297f47597b31527c475fb8',
                    'ce8e0b86a1e9877f42fe9453ede418519115f367',
                    '589bb080f059834829a2a5955bebfd7c2baa110a',
                    'c6ba8f7a1058db3e6b4bc6f1090e932b107605fb',
                    'c0d66f92a95e31c77be08dc9d0f11a16715d1885',
                    '7debcf8a2f57f86663809c58b5c07a398be7674c',
                    '87783129c3f00d2c81a3a8e585eb86a47e39891a',
                    'bc57a9209f096a130dcc5ba7089a8663f758a703',
                    '49345fe87bd1dfad7e682f6554f7472c5576a8c7']

        self.assertTrue(len(gitrev), len(expected))
        for i in range(len(gitrev)):
            self.assertEqual(gitrev[i], expected[i])

        shutil.rmtree(new_path)

    def test_rev_list_branch(self):
        """Test whether the rev-list command returns the commits of a branch, when the latter is given"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        repo = GitRepository.clone(self.git_path, new_path)
        gitrev = repo.rev_list(branches=['lzp'])
        gitrev = [line for line in gitrev]

        expected = ['51a3b654f252210572297f47597b31527c475fb8',
                    '589bb080f059834829a2a5955bebfd7c2baa110a',
                    'c6ba8f7a1058db3e6b4bc6f1090e932b107605fb',
                    'c0d66f92a95e31c77be08dc9d0f11a16715d1885',
                    '7debcf8a2f57f86663809c58b5c07a398be7674c',
                    '87783129c3f00d2c81a3a8e585eb86a47e39891a',
                    'bc57a9209f096a130dcc5ba7089a8663f758a703']

        self.assertTrue(len(gitrev), len(expected))
        for i in range(len(gitrev)):
            self.assertEqual(gitrev[i], expected[i])

        shutil.rmtree(new_path)

    def test_rev_list_no_branch(self):
        """Test whether the rev-list command returns an empty list when no branch is given"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        repo = GitRepository.clone(self.git_path, new_path)
        gitrev = repo.rev_list(branches=[])
        gitrev = [line for line in gitrev]

        expected = []

        self.assertListEqual(gitrev, expected)
        shutil.rmtree(new_path)

    def test_rev_list_from_empty_repository(self):
        """Test if an exception is raised when the repository is empty"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        repo = GitRepository.clone(self.git_empty_path, new_path)
        gitrev = repo.rev_list()

        with self.assertRaises(EmptyRepositoryError):
            _ = [line for line in gitrev]

        shutil.rmtree(new_path)

    def test_log(self):
        """Test log command"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        repo = GitRepository.clone(self.git_path, new_path)
        gitlog = repo.log()
        gitlog = [line for line in gitlog]
        self.assertEqual(len(gitlog), 108)
        self.assertEqual(gitlog[0][:14], "commit bc57a92")

        shutil.rmtree(new_path)

    def test_log_to_date(self):
        """Test if commits are returned before the given date"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        repo = GitRepository.clone(self.git_path, new_path)
        gitlog = repo.log(to_date=datetime.datetime(2014, 2, 11, 22, 7, 49))
        gitlog = [line for line in gitlog]

        self.assertEqual(len(gitlog), 71)
        self.assertEqual(gitlog[0][:14], "commit bc57a92")

        shutil.rmtree(new_path)

    def test_log_from_date(self):
        """Test if commits are returned from the given date"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        repo = GitRepository.clone(self.git_path, new_path)
        gitlog = repo.log(from_date=datetime.datetime(2014, 2, 11, 22, 7, 49))
        gitlog = [line for line in gitlog]

        self.assertEqual(len(gitlog), 36)
        self.assertEqual(gitlog[0][:14], "commit ce8e0b8")

        # Use a timezone, it will return an empty line
        from_date = datetime.datetime(2014, 2, 11, 22, 7, 49,
                                      tzinfo=dateutil.tz.tzoffset(None, -36000))
        gitlog = repo.log(from_date=from_date)
        gitlog = [line for line in gitlog]

        self.assertEqual(gitlog, [])

        shutil.rmtree(new_path)

    def test_log_empty(self):
        """Test if no line is returned when the log is empty"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        repo = GitRepository.clone(self.git_path, new_path)
        gitlog = repo.log(from_date=datetime.datetime(2020, 1, 1, 1, 1, 1))
        gitlog = [line for line in gitlog]

        self.assertListEqual(gitlog, [])

        shutil.rmtree(new_path)

    def test_log_from_empty_repository(self):
        """Test if an exception is raised when the repository is empty"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        repo = GitRepository.clone(self.git_empty_path, new_path)
        gitlog = repo.log()

        with self.assertRaises(EmptyRepositoryError):
            _ = [line for line in gitlog]

        shutil.rmtree(new_path)

    def test_log_alternates(self):
        """Test log command with alternate objects"""

        repo_path = os.path.join(self.tmp_path, 'newrepo')
        repo = GitRepository.clone(self.git_alternates_path, repo_path)

        # Logs are from 'gittest' repository, 'gitalternates' is empty
        self.assertTrue(repo.is_empty())
        self.assertTrue(repo.has_alternates())

        gitlog = repo.log()
        gitlog = [line for line in gitlog]
        self.assertEqual(len(gitlog), 108)
        self.assertEqual(gitlog[0][:14], "commit bc57a92")

        expected_path = os.path.join(self.git_path, 'objects')
        alternates_path = os.path.join(repo_path, 'objects/info/alternates')
        with open(alternates_path, 'r') as f:
            self.assertEqual(f.readline()[:-1], expected_path)

        shutil.rmtree(repo_path)

    def test_git_show(self):
        """Test show command"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        repo = GitRepository.clone(self.git_path, new_path)
        gitshow = repo.show()
        gitshow = [line for line in gitshow]
        self.assertEqual(len(gitshow), 14)
        self.assertEqual(gitshow[0][:14], "commit 456a68e")

        shutil.rmtree(new_path)

    def test_has_loose_objects(self):
        """Test if the repository has loose objects"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        repo = GitRepository.clone(self.git_path, new_path)

        # Create a loose object in the repository
        git_exec(new_path, 'hash-object', '-w', '--stdin',
                 input_data=b"Data test")

        self.assertTrue(repo.has_loose_objects())

        # Group loose objects in a packfile and remove unreachable objects
        git_exec(new_path, 'gc')
        git_exec(new_path, 'prune')

        self.assertFalse(repo.has_loose_objects())

        shutil.rmtree(new_path)

    def test_show_alternates(self):
        """Test show command with alternate objects"""

        repo_path = os.path.join(self.tmp_path, 'newrepo')
        repo = GitRepository.clone(self.git_alternates_path, repo_path)

        # Show is from 'gittest' repository, 'gitalternates' is empty
        self.assertTrue(repo.is_empty())
        self.assertTrue(repo.has_alternates())

        commits = ['51a3b65', '8778312']
        gitshow = repo.show(commits=commits)
        gitshow = [line for line in gitshow]
        self.assertEqual(len(gitshow), 21)
        self.assertEqual(gitshow[0][:14], "commit 51a3b65")
        self.assertEqual(gitshow[11][:14], "commit 8778312")

        expected_path = os.path.join(self.git_path, 'objects')
        alternates_path = os.path.join(repo_path, 'objects/info/alternates')
        with open(alternates_path, 'r') as f:
            self.assertEqual(f.readline()[:-1], expected_path)

        shutil.rmtree(repo_path)

    def test_show_commit_list(self):
        """Test show command using a list of commits"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        repo = GitRepository.clone(self.git_path, new_path)
        commits = ['51a3b65', '8778312']
        gitshow = repo.show(commits=commits)
        gitshow = [line for line in gitshow]
        self.assertEqual(len(gitshow), 21)
        self.assertEqual(gitshow[0][:14], "commit 51a3b65")
        self.assertEqual(gitshow[11][:14], "commit 8778312")

        # When an empty list is given, the output is the
        # data from the last commit
        gitshow = repo.show(commits=[])
        gitshow = [line for line in gitshow]
        self.assertEqual(len(gitshow), 14)
        self.assertEqual(gitshow[0][:14], "commit 456a68e")

        shutil.rmtree(new_path)

    def test_git_show_from_emtpy_repository(self):
        """Test if an exception is raised when the repository is empty"""

        new_path = os.path.join(self.tmp_path, 'newgit')

        repo = GitRepository.clone(self.git_empty_path, new_path)
        gitshow = repo.show()

        with self.assertRaises(EmptyRepositoryError):
            _ = [line for line in gitshow]

        shutil.rmtree(new_path)


class TestGitRepositoryRemovedCommits(TestCaseGit):
    """GitRepository tests for commits removed from the remote repository"""

    @classmethod
    def setUpClass(cls):
        cls.tmp_path = tempfile.mkdtemp(prefix='perceval_')

        data_path = os.path.dirname(os.path.abspath(__file__))
        tar_path = os.path.join(data_path, 'data/git/gittest.tar.gz')
        subprocess.check_call(['tar', '-xzf', tar_path, '-C', cls.tmp_path])

        cls.origin_path = os.path.join(cls.tmp_path, 'gittest')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp_path)

    def setUp(self):
        super().setUp()

        # The working copy acts as the remote repository
        self.working_dirpath = os.path.join(self.tmp_path, 'editgit')
        self.git_path = os.path.join(self.tmp_path, 'newgit')

        shutil.copytree(self.origin_path, self.working_dirpath)
        self.addCleanup(shutil.rmtree, self.working_dirpath)
        self.addCleanup(shutil.rmtree, self.git_path, ignore_errors=True)

        self.repo = GitRepository.clone(self.working_dirpath, self.git_path)

    def test_sync_no_changes(self):
        """Test whether no commits are removed when the remote did not change"""

        new_commits, removed_commits = self.repo.sync(track_removed=True)
        self.assertListEqual(new_commits, [])
        self.assertListEqual(removed_commits, [])

    def test_sync_amended_commit(self):
        """Test whether amended commits are removed but kept in the repository"""

        git_exec(self.working_dirpath, 'checkout', '-b', 'mybranch')
        original_commit = create_commit(self.working_dirpath, 'Testing sync')

        new_commits, removed_commits = self.repo.sync(track_removed=True)
        self.assertListEqual(new_commits, [original_commit])
        self.assertListEqual(removed_commits, [])

        git_exec(self.working_dirpath, 'commit', '--amend', '-m', 'Testing sync (amended)')
        amended_commit = git_exec(self.working_dirpath, 'rev-parse', 'HEAD')

        new_commits, removed_commits = self.repo.sync(track_removed=True)
        self.assertListEqual(new_commits, [amended_commit])
        self.assertListEqual(removed_commits, [original_commit])

        # The object of the removed commit is still in the repository
        object_type = git_exec(self.git_path, 'cat-file', '-t', original_commit)
        self.assertEqual(object_type, 'commit')

    def test_sync_removed_commits_not_repeated(self):
        """Test whether removed commits are returned only once"""

        git_exec(self.working_dirpath, 'checkout', '-b', 'mybranch')
        removed_commit = create_commit(self.working_dirpath, 'Testing sync')

        new_commits, removed_commits = self.repo.sync(track_removed=True)
        self.assertListEqual(new_commits, [removed_commit])
        self.assertListEqual(removed_commits, [])

        git_exec(self.working_dirpath, 'checkout', 'master')
        git_exec(self.working_dirpath, 'branch', '-D', 'mybranch')

        new_commits, removed_commits = self.repo.sync(track_removed=True)
        self.assertListEqual(new_commits, [])
        self.assertListEqual(removed_commits, [removed_commit])

        new_commits, removed_commits = self.repo.sync(track_removed=True)
        self.assertListEqual(new_commits, [])
        self.assertListEqual(removed_commits, [])

    def test_sync_deleted_branch(self):
        """Test whether the commits of a deleted branch are removed"""

        git_exec(self.working_dirpath, 'checkout', '-b', 'mybranch')
        first_commit = create_commit(self.working_dirpath, 'First commit')
        second_commit = create_commit(self.working_dirpath, 'Second commit')

        new_commits, removed_commits = self.repo.sync(track_removed=True)
        self.assertCountEqual(new_commits, [first_commit, second_commit])
        self.assertListEqual(removed_commits, [])

        git_exec(self.working_dirpath, 'checkout', 'master')
        git_exec(self.working_dirpath, 'branch', '-D', 'mybranch')

        new_commits, removed_commits = self.repo.sync(track_removed=True)
        self.assertListEqual(new_commits, [])
        self.assertListEqual(removed_commits, [first_commit, second_commit])

        refs = [ref for ref in discover_refs(self.git_path).keys()]
        refs.sort()
        self.assertListEqual(refs, ['refs/heads/lzp', 'refs/heads/master'])

    def test_sync_deleted_tag(self):
        """Test whether commits only reachable from a tag are removed when the tag is deleted"""

        git_exec(self.working_dirpath, 'checkout', '-b', 'tagged')
        tagged_commit = create_commit(self.working_dirpath, 'Testing tags')
        git_exec(self.working_dirpath, 'tag', '-a', 'v1.0', '-m', 'Version 1.0')
        git_exec(self.working_dirpath, 'checkout', 'master')
        git_exec(self.working_dirpath, 'branch', '-D', 'tagged')

        # The commit is still reachable from the tag
        new_commits, removed_commits = self.repo.sync(track_removed=True)
        self.assertListEqual(new_commits, [tagged_commit])
        self.assertListEqual(removed_commits, [])

        git_exec(self.working_dirpath, 'tag', '-d', 'v1.0')

        new_commits, removed_commits = self.repo.sync(track_removed=True)
        self.assertListEqual(new_commits, [])
        self.assertListEqual(removed_commits, [tagged_commit])

    def test_sync_partially_rewritten_branch(self):
        """Test whether only the rewritten commits of a branch are removed"""

        git_exec(self.working_dirpath, 'checkout', '-b', 'mybranch')
        first_commit = create_commit(self.working_dirpath, 'First commit')
        second_commit = create_commit(self.working_dirpath, 'Second commit')
        third_commit = create_commit(self.working_dirpath, 'Third commit')

        new_commits, removed_commits = self.repo.sync(track_removed=True)
        self.assertCountEqual(new_commits, [first_commit, second_commit, third_commit])
        self.assertListEqual(removed_commits, [])

        # Rewrite the history after the first commit. The second
        # and the third commits are replaced by two new ones, while
        # the first commit is kept.
        git_exec(self.working_dirpath, 'reset', '--hard', first_commit)
        fourth_commit = create_commit(self.working_dirpath, 'Fourth commit')
        fifth_commit = create_commit(self.working_dirpath, 'Fifth commit')

        new_commits, removed_commits = self.repo.sync(track_removed=True)
        self.assertCountEqual(new_commits, [fourth_commit, fifth_commit])
        self.assertListEqual(removed_commits, [second_commit, third_commit])

    def test_sync_commits_reachable_from_alternates(self):
        """Test whether commits reachable from refs of alternate repositories are not removed"""

        git_exec(self.working_dirpath, 'checkout', '-b', 'mybranch')
        branch_commit = create_commit(self.working_dirpath, 'Testing alternates')

        new_commits, removed_commits = self.repo.sync(track_removed=True)
        self.assertListEqual(new_commits, [branch_commit])
        self.assertListEqual(removed_commits, [])

        # Borrow objects from another repository where
        # the commit is still reachable from a branch
        alternate_path = os.path.join(self.tmp_path, 'alternategit')
        git_exec(self.tmp_path, 'clone', '-q', '--bare', self.working_dirpath, alternate_path)
        self.addCleanup(shutil.rmtree, alternate_path)

        alternates_path = os.path.join(self.git_path, 'objects/info/alternates')
        with open(alternates_path, 'w') as f:
            f.write(os.path.join(alternate_path, 'objects') + '\n')

        git_exec(self.working_dirpath, 'checkout', 'master')
        git_exec(self.working_dirpath, 'branch', '-D', 'mybranch')

        new_commits, removed_commits = self.repo.sync(track_removed=True)
        self.assertListEqual(new_commits, [])
        self.assertListEqual(removed_commits, [])

    def test_sync_removed_commits_not_tracked_before(self):
        """Test whether commits removed during a sync without tracking are not returned later"""

        git_exec(self.working_dirpath, 'checkout', '-b', 'mybranch')
        original_commit = create_commit(self.working_dirpath, 'Testing sync')

        new_commits, removed_commits = self.repo.sync(track_removed=True)
        self.assertListEqual(new_commits, [original_commit])
        self.assertListEqual(removed_commits, [])

        git_exec(self.working_dirpath, 'commit', '--amend', '-m', 'Testing sync (amended)')
        amended_commit = git_exec(self.working_dirpath, 'rev-parse', 'HEAD')

        # The original commit is removed in this sync but
        # removed commits are not tracked
        new_commits = self.repo.sync()
        self.assertListEqual(new_commits, [amended_commit])

        # Only the refs changed in the current sync are compared,
        # so the original commit is not returned now
        new_commits, removed_commits = self.repo.sync(track_removed=True)
        self.assertListEqual(new_commits, [])
        self.assertListEqual(removed_commits, [])

    def test_sync_rewound_branch(self):
        """Test whether commits are removed when a branch is rewound"""

        # No new objects are fetched. The merge commit is removed
        # but not the commit from 'lzp' because that branch still
        # exists.
        git_exec(self.working_dirpath, 'reset', '--hard', 'HEAD~1')

        new_commits, removed_commits = self.repo.sync(track_removed=True)
        self.assertListEqual(new_commits, [])
        self.assertListEqual(removed_commits, ['456a68ee1407a77f3e804a30dff245bb6c6b872f'])


if __name__ == "__main__":
    unittest.main()
