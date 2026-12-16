{
    'name': '碰个头 · 左侧应用轨',
    'author': 'PengGeTou',
    'version': '19.0.1.1.34',
    'category': 'Hidden',
    'summary': '全高 S0 一级应用轨；应用内功能段仍用顶栏 sections',
    'depends': ['web', 'mail'],
    'data': [
        'data/discuss_erp_menu_actions.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'pgt_nav/static/src/scss/left_nav.scss',
            'pgt_nav/static/src/scss/navbar_sections.scss',
            'pgt_nav/static/src/scss/control_panel.scss',
            'pgt_nav/static/src/scss/shell_layout.scss',
            'pgt_nav/static/src/scss/discuss_shell.scss',
            'pgt_nav/static/src/js/pgt_nav_utils.js',
            'pgt_nav/static/src/js/navbar_sections.js',
            'pgt_nav/static/src/js/navbar_dropdown.js',
            'pgt_nav/static/src/js/left_nav.js',
            'pgt_nav/static/src/js/shell_sync.js',
            'pgt_nav/static/src/xml/left_nav.xml',
            'pgt_nav/static/src/xml/navbar_inherit.xml',
        ],
        'web.assets_web_dark': [
            'pgt_nav/static/src/scss/left_nav.dark.scss',
            'pgt_nav/static/src/scss/navbar_sections.dark.scss',
        ],
    },
    'installable': True,
    'license': 'LGPL-3',
}