"""Read-only display labels established on the observed NBA 2K27 build.

The catalog joins the prior video/roster matches to keys stable across two
fresh roster exports. It is not a native season getter or a write mapping.
"""

from collections import Counter

TEAM_IDENTITY_BUILD = '6ad2e48c:36532000'

# (OriginalType, OriginalId candidate): (observed base name, display label).
# Catalog populated from the 66 Classic and 30 All-Time reference matches.
TEAM_LABELS = {(1, 551): ('Chicago Bulls', '1985-86 Chicago Bulls'),
 (1, 552): ('Boston Celtics', '1985-86 Boston Celtics'),
 (1, 555): ('Cleveland Cavaliers', '1989-90 Cleveland Cavaliers'),
 (1, 557): ('Los Angeles Lakers', '1990-91 Los Angeles Lakers'),
 (1, 560): ('New York Knicks', '1994-95 New York Knicks'),
 (1, 561): ('Chicago Bulls', '1995-96 Chicago Bulls'),
 (1, 562): ('Seattle SuperSonics', '1995-96 Seattle SuperSonics'),
 (1, 565): ('Chicago Bulls', '1997-98 Chicago Bulls'),
 (1, 566): ('Utah Jazz', '1997-98 Utah Jazz'),
 (1, 567): ('Chicago Bulls', '1990-91 Chicago Bulls'),
 (1, 570): ('Los Angeles Lakers', '1964-65 Los Angeles Lakers'),
 (1, 571): ('Milwaukee Bucks', '1970-71 Milwaukee Bucks'),
 (1, 572): ('Los Angeles Lakers', '1970-71 Los Angeles Lakers'),
 (1, 574): ('New York Knicks', '1971-72 New York Knicks'),
 (1, 576): ('Milwaukee Bucks', '1984-85 Milwaukee Bucks'),
 (1, 577): ('Atlanta Hawks', '1985-86 Atlanta Hawks'),
 (1, 578): ('Los Angeles Lakers', '1986-87 Los Angeles Lakers'),
 (1, 579): ('Detroit Pistons', '1988-89 Detroit Pistons'),
 (1, 580): ('Chicago Bulls', '1988-89 Chicago Bulls'),
 (1, 582): ('Portland Trail Blazers', '1990-91 Portland Trail Blazers'),
 (1, 583): ('Golden State Warriors', '1990-91 Golden State Warriors'),
 (1, 584): ('Chicago Bulls', '1992-93 Chicago Bulls'),
 (1, 586): ('Charlotte Hornets', '1992-93 Charlotte Hornets'),
 (1, 588): ('Denver Nuggets', '1993-94 Denver Nuggets'),
 (1, 589): ('Houston Rockets', '1993-94 Houston Rockets'),
 (1, 590): ('Orlando Magic', '1994-95 Orlando Magic'),
 (1, 591): ('Los Angeles Lakers', '1997-98 Los Angeles Lakers'),
 (1, 592): ('San Antonio Spurs', '1997-98 San Antonio Spurs'),
 (1, 594): ('Philadelphia 76ers', '1976-77 Philadelphia 76ers'),
 (1, 595): ('Philadelphia 76ers', '2000-01 Philadelphia 76ers'),
 (1, 650): ('Toronto Raptors', '1999-00 Toronto Raptors'),
 (1, 651): ('Portland Trail Blazers', '1999-00 Portland Trail Blazers'),
 (1, 652): ('Los Angeles Lakers', '2000-01 Los Angeles Lakers'),
 (1, 653): ('Dallas Mavericks', '2002-03 Dallas Mavericks'),
 (1, 654): ('Detroit Pistons', '2003-04 Detroit Pistons'),
 (1, 655): ('Minnesota Timberwolves', '2003-04 Minnesota Timberwolves'),
 (1, 656): ('Phoenix Suns', '2004-05 Phoenix Suns'),
 (1, 657): ('Miami Heat', '2005-06 Miami Heat'),
 (1, 658): ('Cleveland Cavaliers', '2006-07 Cleveland Cavaliers'),
 (1, 659): ('Boston Celtics', '2007-08 Boston Celtics'),
 (1, 660): ('Houston Rockets', '2007-08 Houston Rockets'),
 (1, 661): ('Miami Heat', '2012-13 Miami Heat'),
 (1, 729): ('Miami Heat', '1996-97 Miami Heat'),
 (1, 730): ('New York Knicks', '1998-99 New York Knicks'),
 (1, 731): ('Sacramento Kings', '2001-02 Sacramento Kings'),
 (1, 732): ('New Jersey Nets', '2001-02 New Jersey Nets'),
 (1, 733): ('Los Angeles Lakers', '2003-04 Los Angeles Lakers'),
 (1, 734): ('San Antonio Spurs', '2004-05 San Antonio Spurs'),
 (1, 735): ('Golden State Warriors', '2006-07 Golden State Warriors'),
 (1, 737): ('Denver Nuggets', '2007-08 Denver Nuggets'),
 (1, 740): ('Chicago Bulls', '2010-11 Chicago Bulls'),
 (1, 741): ('Oklahoma City Thunder', '2011-12 Oklahoma City Thunder'),
 (1, 742): ('Memphis Grizzlies', '2005-06 Memphis Grizzlies'),
 (1, 743): ('Dallas Mavericks', '2010-11 Dallas Mavericks'),
 (1, 745): ('New York Knicks', '2011-12 New York Knicks'),
 (1, 746): ('Memphis Grizzlies', '2012-13 Memphis Grizzlies'),
 (1, 747): ('Indiana Pacers', '2013-14 Indiana Pacers'),
 (1, 748): ('Golden State Warriors', '2015-16 Golden State Warriors'),
 (1, 890): ('Phoenix Suns', '2002-03 Phoenix Suns'),
 (1, 891): ('Washington Wizards', '2006-07 Washington Wizards'),
 (1, 892): ('Portland Trail Blazers', '2009-10 Portland Trail Blazers'),
 (1, 893): ('San Antonio Spurs', '2013-14 San Antonio Spurs'),
 (1, 894): ('Los Angeles Clippers', '2013-14 Los Angeles Clippers'),
 (1, 895): ('Cleveland Cavaliers', '2015-16 Cleveland Cavaliers'),
 (1, 923): ('Golden State Warriors', '2016-17 Golden State Warriors'),
 (1, 924): ('Toronto Raptors', '2018-19 Toronto Raptors'),
 (27, 770): ('Philadelphia 76ers', 'All-Time Philadelphia 76ers'),
 (27, 771): ('Milwaukee Bucks', 'All-Time Milwaukee Bucks'),
 (27, 772): ('Chicago Bulls', 'All-Time Chicago Bulls'),
 (27, 773): ('Cleveland Cavaliers', 'All-Time Cleveland Cavaliers'),
 (27, 774): ('Boston Celtics', 'All-Time Boston Celtics'),
 (27, 775): ('Los Angeles Clippers', 'All-Time Los Angeles Clippers'),
 (27, 776): ('Memphis Grizzlies', 'All-Time Memphis Grizzlies'),
 (27, 777): ('Atlanta Hawks', 'All-Time Atlanta Hawks'),
 (27, 778): ('Miami Heat', 'All-Time Miami Heat'),
 (27, 779): ('Charlotte Hornets', 'All-Time Charlotte Hornets'),
 (27, 780): ('Utah Jazz', 'All-Time Utah Jazz'),
 (27, 781): ('Sacramento Kings', 'All-Time Sacramento Kings'),
 (27, 782): ('New York Knicks', 'All-Time New York Knicks'),
 (27, 783): ('Los Angeles Lakers', 'All-Time Los Angeles Lakers'),
 (27, 784): ('Orlando Magic', 'All-Time Orlando Magic'),
 (27, 785): ('Dallas Mavericks', 'All-Time Dallas Mavericks'),
 (27, 786): ('Brooklyn Nets', 'All-Time Brooklyn Nets'),
 (27, 787): ('Denver Nuggets', 'All-Time Denver Nuggets'),
 (27, 788): ('Indiana Pacers', 'All-Time Indiana Pacers'),
 (27, 789): ('New Orleans Pelicans', 'All-Time New Orleans Pelicans'),
 (27, 790): ('Detroit Pistons', 'All-Time Detroit Pistons'),
 (27, 791): ('Toronto Raptors', 'All-Time Toronto Raptors'),
 (27, 792): ('Houston Rockets', 'All-Time Houston Rockets'),
 (27, 793): ('San Antonio Spurs', 'All-Time San Antonio Spurs'),
 (27, 794): ('Phoenix Suns', 'All-Time Phoenix Suns'),
 (27, 795): ('Oklahoma City Thunder', 'All-Time Oklahoma City Thunder'),
 (27, 796): ('Minnesota Timberwolves', 'All-Time Minnesota Timberwolves'),
 (27, 797): ('Portland Trail Blazers', 'All-Time Portland Trail Blazers'),
 (27, 798): ('Golden State Warriors', 'All-Time Golden State Warriors'),
 (27, 799): ('Washington Wizards', 'All-Time Washington Wizards')}


def populate_team_labels(teams, build):
    """Label only known, unambiguous keys on this exact executable build."""
    for team in teams:
        metadata = team.get('metadata', {})
        for field in ('team_display_name', 'team_label_base_name'):
            metadata.pop(field, None)
    if build.casefold() != TEAM_IDENTITY_BUILD:
        return

    def key(team):
        metadata = team.get('metadata', {})
        values = (metadata.get('original_team_type'), metadata.get('original_team_id_candidate'))
        return values if all(type(value) is int for value in values) else None

    counts = Counter(key(team) for team in teams)
    for team in teams:
        identity = key(team)
        entry = TEAM_LABELS.get(identity)
        metadata = team.get('metadata', {})
        if (entry and counts[identity] == 1 and metadata.get('source') == 'game'
                and team.get('name') == entry[0]):
            metadata['team_label_base_name'] = team['name']
            metadata['team_display_name'] = entry[1]
