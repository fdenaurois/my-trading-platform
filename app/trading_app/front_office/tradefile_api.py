"""Trade file route: GET /api/tradefile?id=&asof= returns the trade file, version 2 (Atlas layout), that the trade screen is
drawn from (trading_app/tradefile.py). No tables, no workflow."""


def r_tradefile(app, a):
    if not a.get('id'):
        raise ValueError('give a trade id')
    return app.screens.trade_file(a['id'], a.get('asof'))


ROUTES = {'GET /api/tradefile': r_tradefile}
