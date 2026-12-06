import unittest
from kristalizer.wikidata_topics import object_value,Deferred
class Structured(unittest.TestCase):
    def test_exact_day(self):
        v={'time':'+1879-03-14T00:00:00Z','precision':11,'before':0,'after':0,'timezone':0,'calendarmodel':'http://www.wikidata.org/entity/Q1985727'}
        def sn(x):return {'datatype':'time','snaktype':'value','datavalue':{'type':'time','value':x}}
        self.assertEqual(object_value(sn(v)),{'kind':'literal','datatype':'date','value':'1879-03-14'})
        for change in ({'precision':9},{'before':1},{'time':'+1879-02-30T00:00:00Z'},{'calendarmodel':'http://www.wikidata.org/entity/Q1985786'},{'timezone':60}):
            with self.assertRaises(Deferred):object_value(sn({**v,**change}))
    def test_exact_unitless_integer(self):
        v={'amount':'+12','lowerBound':'+12','upperBound':'+12','unit':'1'}
        def sn(x):return {'datatype':'quantity','snaktype':'value','datavalue':{'type':'quantity','value':x}}
        self.assertEqual(object_value(sn(v))['value'],12)
        for change in ({'unit':'http://www.wikidata.org/entity/Q11573'},{'upperBound':'+13'},{'amount':'+12.5'},{'lowerBound':None}):
            with self.assertRaises(Deferred):object_value(sn({**v,**change}))
if __name__=='__main__':unittest.main()
