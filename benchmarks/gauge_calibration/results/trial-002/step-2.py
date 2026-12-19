import glob,json
for filename in sorted(glob.glob('library/*.json')):
    d=json.load(open(filename))
    print(d['query'],d['version'])
    for h in d['hits']:
        print(h['rank'],h['formal_name'],h['type'] if 'abs' in h['formal_name'] else '')
