import pytest
from fastapi import HTTPException

from app import main
from app.admin_api import edit_master
from app.permissions import TEAMS


def test_custom_team_value_can_be_deleted():
    lists = {'Team': [*TEAMS, 'DevOps']}

    result = edit_master(lists, 'Team', 'delete', 'DevOps')

    assert result['Team'] == TEAMS


@pytest.mark.parametrize('operation', ['delete', 'rename'])
def test_required_team_values_cannot_be_removed_or_renamed(operation):
    lists = {'Team': [*TEAMS, 'DevOps']}

    with pytest.raises(HTTPException, match='Required team values'):
        edit_master(lists, 'Team', operation, TEAMS[0], 'Other Team')


def test_custom_team_value_can_be_removed_from_manual_list_edit():
    lists = {'Team': [*TEAMS, 'DevOps']}

    result = edit_master(lists, 'Team', 'modify', '', replacement=TEAMS)

    assert result['Team'] == TEAMS


def test_manual_list_edit_must_keep_required_team_values():
    lists = {'Team': [*TEAMS, 'DevOps']}

    with pytest.raises(HTTPException, match='Required workflow and request-type'):
        edit_master(lists, 'Team', 'modify', '', replacement=TEAMS[1:])


def test_dropdown_add_rejects_case_insensitive_duplicate():
    lists = {'Regression?': ['Yes', 'No', 'NA']}

    with pytest.raises(HTTPException, match='unique and nonempty'):
        edit_master(lists, 'Regression?', 'add', 'yes')


def test_dropdown_replace_rejects_case_insensitive_duplicates():
    lists = {'Regression?': ['Yes', 'No']}

    with pytest.raises(HTTPException, match='unique nonempty'):
        edit_master(lists, 'Regression?', 'modify', '', replacement=['Yes', 'yes'])
