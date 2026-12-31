package iq;

import jakarta.servlet.http.HttpServletRequest;
import java.util.*;
import java.nio.charset.StandardCharsets;
import java.io.*;
import java.sql.SQLException;
import org.springframework.core.io.ClassPathResource;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.*;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@RestController
@RequestMapping("/api/shop")
@EnableScheduling
public class ShopDemo {
    static final String[] NAMES={"Order import","Clean orders","Inventory","Revenue","Management report"};
    static final int[] PERIOD={30,45,60,120,180};
    static final int[][] INPUTS={{},{0},{1},{1},{2,3}};
    private final JdbcTemplate db;
    private final TransactionTemplate tx, task;

    public ShopDemo(JdbcTemplate db, PlatformTransactionManager manager) {
        this.db=db;
        tx=new TransactionTemplate(manager);
        task=new TransactionTemplate(manager);
        task.setPropagationBehavior(TransactionDefinition.PROPAGATION_NESTED);
    }

    record Options(int speed,boolean repeat){}
    @PostMapping("/start")
    synchronized Map<String,Object> start(HttpServletRequest request,@RequestBody Options opts){
        Pipeline.auth(request);
        if(opts.speed()!=1 && opts.speed()!=10)throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        if(active()!=null)throw new ResponseStatusException(HttpStatus.CONFLICT,"An exercise is already running.");
        db.update("insert into shop_demo(speed,repeat_demo) values(?,?)",opts.speed(),opts.repeat());
        return snapshot(null);
    }
    @PostMapping("/stop")
    synchronized Map<String,Object> stop(HttpServletRequest request){
        Pipeline.auth(request);
        db.update("update shop_demo set state='Stopped',finished=clock_timestamp() where state='Running'");
        return snapshot(null);
    }
    @GetMapping
    Map<String,Object> show(HttpServletRequest request,@RequestParam(required=false) Long id){
        Pipeline.auth(request);
        return snapshot(id);
    }
    private Map<String,Object> snapshot(Long id){
        Map<String,Object> data=new LinkedHashMap<>();
        data.put("names",NAMES);
        data.put("periods",PERIOD);
        data.put("inputs",INPUTS);
        var runs=db.queryForList("select id,started,state from shop_demo order by id desc");
        data.put("runs",runs);
        if(runs.isEmpty())return data;
        if(id==null)id=((Number)runs.get(0).get("id")).longValue();
        var rows=db.queryForList("""
            select *, least(360, floor(extract(epoch from (coalesce(finished,clock_timestamp())-started))*speed)) as elapsed,
             (select count(*) from shop_raw where demo=d.id) as imported,
             (select count(*) from shop_clean where demo=d.id) as cleaned
            from shop_demo d where id=?""",id);
        if(rows.isEmpty())throw new ResponseStatusException(HttpStatus.NOT_FOUND);
        data.put("run",rows.get(0));
        data.put("events",db.queryForList("select * from shop_events where demo=? order by id desc",id));
        return data;
    }
    private Map<String,Object> active(){
        var rows=db.queryForList("""
            select *,extract(epoch from (clock_timestamp()-started))*speed as elapsed
            from shop_demo where state='Running'""");
        return rows.isEmpty()?null:rows.get(0);
    }

    @Scheduled(fixedDelay=250)
    public synchronized void poll(){
        var run=active();
        if(run==null)return;
        long id=((Number)run.get("id")).longValue();
        int step=(int)run.get("step")+1;
        if(((Number)run.get("elapsed")).doubleValue()<step*15)return;
        tx.executeWithoutResult(ignored->{
            // A transaction for each due time; every job gets its own savepoint.
            int tick=step*15;
            String[] last=new String[NAMES.length];
            for(var e:db.queryForList("select distinct on(job) job,status from shop_events where demo=? order by job,id desc",id))
                last[(int)e.get("job")]=(String)e.get("status");
            for(int job=0;job<NAMES.length;job++){
                if(tick%PERIOD[job]!=0)continue;
                String previous=last[job];
                int blocker=blocked(job,last);
                long start=System.nanoTime();
                String status,detail;
                if(blocker>=0){
                    status="Blocked";
                    detail="Waiting for "+NAMES[blocker]+". Last good output kept.";
                }else{
                    final int index=job;
                    try{
                        detail=task.execute(s->perform(id,index,tick));
                        status="Healthy";
                    }catch(Exception error){
                        status="Failed";
                        Throwable cause=error;
                        while(cause.getCause()!=null)cause=cause.getCause();
                        if(cause instanceof SQLException ex && "23505".equals(ex.getSQLState()))
                            detail="Duplicate order ID 1002. PostgreSQL rejected the batch and rolled it back.";
                        else if(cause instanceof FileNotFoundException)
                            detail="Order feed missing. Last good batch retained.";
                        else detail="Job rolled back: "+cause.getClass().getSimpleName();
                    }
                }
                int ms=(int)((System.nanoTime()-start)/1000000L);
                if(job==3 && status.equals("Healthy") && ms>500){
                    status="Slow";
                    detail+=" Above 500 ms budget.";
                }
                boolean wasBad=previous!=null && !previous.equals("Healthy");
                String transition=status.equals("Healthy")?(wasBad?"Recovered":""):
                    (wasBad?"":"Opened");
                db.update("insert into shop_events(demo,job,tick,ms,status,detail,transition) values(?,?,?,?,?,?,?)",
                    id,job,tick,ms,status,detail,transition);
                last[job]=status;
            }
            db.update("update shop_demo set step=? where id=?",step,id);
            if(tick==360){
                db.update("update shop_demo set state='Finished',finished=clock_timestamp() where id=?",id);
                if(Boolean.TRUE.equals(run.get("repeat_demo")))
                    db.update("insert into shop_demo(speed,repeat_demo) values(?,true)",run.get("speed"));
            }
        });
    }

    // A stale upstream input blocks downstream publication even before the next intermediate run.
    private int blocked(int job,String[] last){
        for(int parent:INPUTS[job]){
            if(!"Healthy".equals(last[parent]) && !"Slow".equals(last[parent]))return parent;
            int ancestor=blocked(parent,last);
            if(ancestor>=0)return ancestor;
        }
        return -1;
    }

    private String perform(long id,int job,int tick){
        switch(job){
            case 0:
                String fixture=tick==60?"duplicate":tick==90||tick==120?"missing":tick<60?"opening":"corrected";
                db.update("delete from shop_raw where demo=?",id);
                try(var stream=new ClassPathResource("shop/"+fixture+".csv").getInputStream()){
                    var lines=new String(stream.readAllBytes(),StandardCharsets.UTF_8).lines().skip(1).toList();
                    for(String line:lines){
                        var parts=line.split(",");
                        db.update("insert into shop_raw values(?,?,?)",id,Integer.parseInt(parts[0]),Integer.parseInt(parts[1]));
                    }
                    return lines.size()+" orders imported from "+fixture+".csv";
                }catch(IOException e){throw new UncheckedIOException(e);}
            case 1:
                db.update("delete from shop_clean where demo=?",id);
                int n=db.update("insert into shop_clean select * from shop_raw where demo=? and amount>0",id);
                return n+" orders validated";
            case 2:
                int stock=100-db.queryForObject("select count(*) from shop_clean where demo=?",Integer.class,id);
                db.update("update shop_demo set stock=? where id=?",stock,id);
                return stock+" units remaining (one per order)";
            case 3:
                if(tick==240)db.queryForList("select pg_sleep(0.8)");
                int amount=db.queryForObject("select sum(amount) from shop_clean where demo=?",Integer.class,id);
                db.update("update shop_demo set revenue=? where id=?",amount,id);
                return "INR "+amount+" calculated.";
            default:
                String report=db.queryForObject("select concat('INR ',revenue,' sales / ',stock,' units left') from shop_demo where id=?",String.class,id);
                db.update("update shop_demo set report=? where id=?",report,id);
                return "Published: "+report;
        }
    }
}
