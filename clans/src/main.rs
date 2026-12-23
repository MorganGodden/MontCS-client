//! Prints each player's clan tag in a CS2 demo, as "SteamID<tab>tag". CS Demo Manager only gives one a team, which not
//! every player in it wears.
use source2_demo::prelude::*;
use std::collections::BTreeMap;

#[derive(Default)]
struct Clans(BTreeMap<u64, String>);

#[observer]
#[uses_entities]
impl Clans {
    #[on_entity("CCSPlayerController")]
    fn player(&mut self, _ctx: &Context, _event: EntityEvents, player: &Entity) -> ObserverResult {
        let id: Option<u64> = try_property!(player, "m_steamID");
        let tag: Option<String> = try_property!(player, "m_szClan");
        if let (Some(id @ 1..), Some(tag)) = (id, tag) {
            if !tag.is_empty() && self.0.get(&id) != Some(&tag) {
                self.0.insert(id, tag);
            }
        }
        Ok(())
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let path = std::env::args_os().nth(1).ok_or("Usage: montcs-clans <demo>")?;
    let mut parser = Parser::from_reader(std::io::BufReader::new(std::fs::File::open(path)?))?;
    let clans = parser.register_observer::<Clans>();
    parser.run_to_end()?;
    for (id, tag) in &clans.borrow().0 {
        println!("{id}\t{tag}");
    }
    Ok(())
}
